"""Verify IPv4 NAT using actual UDP packets in disposable namespaces."""

import os
import shutil
import subprocess
import sys
from contextlib import ExitStack
from uuid import uuid4

import pytest

from networkforge.firewall.rules import render_ipv4_masquerade
from networkforge.firewall.table import NftTable

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_KERNEL_TESTS") != "1",
    reason="Explicit kernel integration opt-in required",
)


def test_nat_packet_round_trip():
    if os.geteuid() != 0 or not shutil.which("ip") or not shutil.which("nft"):
        pytest.fail("Kernel tests require root, iproute2 and nftables")
    token = uuid4().hex[:8]
    lan, router, wan = (f"nf-{token}-{role}" for role in ("lan", "router", "wan"))

    def run(*args, input_text=None):
        return subprocess.run(
            args, input=input_text, capture_output=True, text=True, check=True, timeout=15
        )

    def ns(name, *args, input_text=None):
        return run("ip", "netns", "exec", name, *args, input_text=input_text)

    with ExitStack() as cleanup:
        for name in (lan, router, wan):
            run("ip", "netns", "add", name)
            cleanup.callback(run, "ip", "netns", "delete", name)
            ns(name, "ip", "link", "set", "lo", "up")
        ns(
            router,
            "ip",
            "link",
            "add",
            "lan0",
            "type",
            "veth",
            "peer",
            "name",
            "eth0",
            "netns",
            lan,
        )
        ns(
            router,
            "ip",
            "link",
            "add",
            "wan0",
            "type",
            "veth",
            "peer",
            "name",
            "eth0",
            "netns",
            wan,
        )
        for name, device, address in (
            (lan, "eth0", "192.0.2.2/24"),
            (router, "lan0", "192.0.2.1/24"),
            (router, "wan0", "198.51.100.1/24"),
            (wan, "eth0", "198.51.100.2/24"),
        ):
            ns(name, "ip", "addr", "add", address, "dev", device)
            ns(name, "ip", "link", "set", device, "up")
        ns(lan, "ip", "route", "add", "default", "via", "192.0.2.1")
        ns(router, "sysctl", "-w", "net.ipv4.ip_forward=1")
        table = NftTable("networkforge_common")
        rules = (
            "table inet networkforge_common {\n"
            + render_ipv4_masquerade("lan0", "wan0", chain="shared_nat")
            + "}\n"
        )
        table.install(
            table.owned(rules, uuid4()), lambda text: ns(router, "nft", "-f", "-", input_text=text)
        )
        server_code = (
            "import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); "
            "s.bind(('198.51.100.2', 19001)); s.settimeout(5); "
            "print('ready',flush=True); data,peer=s.recvfrom(1024); "
            "assert peer[0]=='198.51.100.1',peer; s.sendto(data,peer)"
        )
        client_code = (
            "import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); "
            "s.settimeout(5); s.sendto(b'networkforge',('198.51.100.2',19001)); "
            "assert s.recvfrom(1024)[0]==b'networkforge'"
        )
        with subprocess.Popen(
            ["ip", "netns", "exec", wan, sys.executable, "-c", server_code],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as server:
            try:
                assert server.stdout is not None
                assert server.stdout.readline().strip() == "ready"
                ns(lan, sys.executable, "-c", client_code)
                _, errors = server.communicate(timeout=10)
                assert server.returncode == 0, errors
            finally:
                if server.poll() is None:
                    server.kill()
                    server.wait(timeout=5)
