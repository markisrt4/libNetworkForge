"""! @brief Opt-in encrypted WireGuard kernel integration."""

import json
import os
import shutil
import subprocess
import sys
import time
from ipaddress import IPv4Address, ip_network
from pathlib import Path
from uuid import uuid4

import pytest

from networkforge.nft_forward_guard import OwnedForwardGuard
from networkforge.vpn_client_plan import ClientPlan
from networkforge.vpn_dhcp import render_dhcp_dns
from networkforge.vpn_firewall import VpnForwardPolicy
from networkforge.vpn_policy_routes import plan_policy_routes
from networkforge.vpn_route_executor import RouteExecutor
from networkforge.vpn_routes import VpnRoutePlan

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_KERNEL_TESTS") != "1",
    reason="Explicit kernel integration opt-in required",
)


@pytest.mark.parametrize(("masquerade", "dhcp"), [(False, False), (True, False), (True, True)])
def test_encrypted_wireguard_recovery(masquerade: bool, dhcp: bool, tmp_path: Path) -> None:
    if dhcp and not all(shutil.which(t) for t in ("dnsmasq", "udhcpc")):
        pytest.fail("DHCP integration requires dnsmasq and udhcpc")
    if os.geteuid() != 0 or not all(shutil.which(t) for t in ("ip", "wg", "nft", "ping")):
        pytest.fail("WireGuard integration requires root, iproute2, wg, nft and ping")
    prefix = f"nf-wg-{uuid4().hex[:8]}"
    router, lan, peer = (f"{prefix}-{suffix}" for suffix in ("r", "l", "p"))
    created: list[str] = []
    server: subprocess.Popen[str] | None = None
    client: subprocess.Popen[str] | None = None
    dns_servers: list[subprocess.Popen[str]] = []
    probe = Path(__file__).with_name("wireguard_dns_probe.py")

    def resolves(address: str, transport: str) -> bool:
        return (
            subprocess.run(
                [
                    "ip",
                    "netns",
                    "exec",
                    lan,
                    sys.executable,
                    str(probe),
                    "query",
                    address,
                    transport,
                ],
                check=False,
                timeout=5,
            ).returncode
            == 0
        )

    def run(ns: str, *args: str, data: str | None = None) -> str:
        result = subprocess.run(
            ["ip", "netns", "exec", ns, *args],
            input=data,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if result.returncode:
            pytest.fail(f"Namespace operation failed: {args[:3]}: {result.stderr}")
        return result.stdout

    def ping(address: str) -> bool:
        return (
            subprocess.run(
                ["ip", "netns", "exec", lan, "ping", "-4", "-c", "1", "-W", "2", address],
                capture_output=True,
                check=False,
                timeout=5,
            ).returncode
            == 0
        )

    def dns_counts() -> list[int]:
        inventory = json.loads(run(peer, "nft", "-j", "list", "table", "inet", "nf_dns_observe"))
        return [
            expr["counter"]["packets"]
            for item in inventory["nftables"]
            for expr in item.get("rule", {}).get("expr", [])
            if "counter" in expr
        ]

    try:
        for ns in (router, lan, peer):
            subprocess.run(["ip", "netns", "add", ns], check=True, timeout=15)
            created.append(ns)
            run(ns, "ip", "link", "set", "lo", "up")
        for interface, remote, subnet in (
            ("lan0", lan, "192.0.2"),
            ("wan0", peer, "198.51.100"),
        ):
            run(
                router,
                "ip",
                "link",
                "add",
                interface,
                "type",
                "veth",
                "peer",
                "name",
                "eth0",
                "netns",
                remote,
            )
            run(router, "ip", "addr", "add", f"{subnet}.1/24", "dev", interface)
            run(remote, "ip", "addr", "add", f"{subnet}.2/24", "dev", "eth0")
            run(router, "ip", "link", "set", interface, "up")
            run(remote, "ip", "link", "set", "eth0", "up")
        run(lan, "ip", "route", "add", "default", "via", "192.0.2.1")
        run(router, "sysctl", "-w", "net.ipv4.ip_forward=1")
        run(peer, "ip", "route", "add", "192.0.2.0/24", "via", "198.51.100.1")
        assert ping("198.51.100.2")
        if dhcp:
            run(
                peer,
                "nft",
                "-f",
                "-",
                data="""
table inet nf_dns_observe {
    chain ingress {
        type filter hook prerouting priority -300; policy accept;
        iifname "eth0" udp dport 53 counter
        iifname "eth0" tcp dport 53 counter
        iifname "wg0" udp dport 53 counter
        iifname "wg0" tcp dport 53 counter
    }
}
""",
            )
            # Positive control: plaintext probes must reach the WAN observer.
            for transport in ("udp", "tcp"):
                assert not resolves("198.51.100.2", transport)
            baseline = dns_counts()
            assert all(count > 0 for count in baseline[:2])
            assert baseline[2:] == [0, 0]
        for ns, address in ((router, "10.77.0.1/24"), (peer, "10.77.0.2/24")):
            run(ns, "ip", "link", "add", "wg0", "type", "wireguard")
            run(ns, "ip", "addr", "add", address, "dev", "wg0")
        router_key = run(router, "wg", "genkey")
        peer_key = run(peer, "wg", "genkey")
        router_public = run(router, "wg", "pubkey", data=router_key).strip()
        peer_public = run(peer, "wg", "pubkey", data=peer_key).strip()
        run(router, "wg", "set", "wg0", "private-key", "/dev/stdin", data=router_key)
        run(peer, "wg", "set", "wg0", "private-key", "/dev/stdin", data=peer_key)
        run(
            peer,
            "wg",
            "set",
            "wg0",
            "listen-port",
            "51820",
            "peer",
            router_public,
            "allowed-ips",
            "10.77.0.1/32" if masquerade else "10.77.0.1/32,192.0.2.0/24",
        )
        run(
            router,
            "wg",
            "set",
            "wg0",
            "peer",
            peer_public,
            "allowed-ips",
            "0.0.0.0/0",
            "endpoint",
            "198.51.100.2:51820",
        )
        run(peer, "ip", "link", "set", "wg0", "up")
        if masquerade:
            run(peer, "ip", "route", "del", "192.0.2.0/24")
        else:
            run(peer, "ip", "route", "replace", "192.0.2.0/24", "dev", "wg0")
        run(router, "ip", "link", "set", "wg0", "up")
        policy = VpnForwardPolicy("lan0", "wg0", protect_dns=True, masquerade_ipv4=masquerade)
        owner = uuid4()
        guard = OwnedForwardGuard(
            lambda rules: run(router, "nft", "-f", "-", data=rules),
            lambda: run(
                router, "nft", "--json", "--numeric", "list", "table", "inet", "networkforge_vpn"
            ),
        )
        routes = VpnRoutePlan("wg0", (ip_network("0.0.0.0/0"),))
        commands = plan_policy_routes(policy, routes, 1000, 2000)
        executor = RouteExecutor(lambda command: run(router, *command))
        executor.require_unused(1000, 2000)
        guard.install(policy, owner)
        executor.prepare(commands)
        assert not ping("198.51.100.2")
        executor.activate_verified(commands, policy, routes, 1000, 2000)
        if dhcp:
            plan = ClientPlan(policy, routes, commands, 1000, 2000, (IPv4Address("10.77.0.2"),))
            config = tmp_path / "dnsmasq.conf"
            config.write_text(
                "port=0\ninterface=lan0\nbind-interfaces\n"
                "dhcp-range=192.0.2.10,192.0.2.20,255.255.255.0,1h\n"
                "dhcp-option=option:router,192.0.2.1\n"
                f"dhcp-leasefile={tmp_path / 'server.leases'}\n" + render_dhcp_dns(plan),
                encoding="utf-8",
            )
            script = tmp_path / "lease.sh"
            script.write_text(
                "#!/bin/sh\nset -eux\n"
                'case "$1" in bound|renew)\n'
                'ip addr replace "$ip/24" dev "$interface"\n'
                'ip route replace default via "$router" dev "$interface"\n'
                f'printf "%s\\n" "$dns" > "{tmp_path / "dns.tmp"}"\n'
                f'mv "{tmp_path / "dns.tmp"}" "{tmp_path / "dns"}"\n'
                ";; esac\n",
                encoding="utf-8",
            )
            script.chmod(0o700)
            run(lan, "ip", "addr", "flush", "dev", "eth0")
            with (
                (tmp_path / "server.log").open("w") as server_log,
                (tmp_path / "client.log").open("w") as client_log,
            ):
                server = subprocess.Popen(
                    [
                        "ip",
                        "netns",
                        "exec",
                        router,
                        "dnsmasq",
                        "--keep-in-foreground",
                        f"--conf-file={config}",
                        "--pid-file=",
                        "--user=root",
                        "--log-dhcp",
                        "--log-facility=-",
                    ],
                    stdout=server_log,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                client = subprocess.Popen(
                    [
                        "ip",
                        "netns",
                        "exec",
                        lan,
                        "udhcpc",
                        "-f",
                        "-n",
                        "-i",
                        "eth0",
                        "-s",
                        str(script),
                        "-p",
                        str(tmp_path / "client.pid"),
                    ],
                    stdout=client_log,
                    stderr=subprocess.STDOUT,
                    text=True,
                )

            def diagnostics() -> str:
                return "\n".join(
                    f"=== {name} ===\n" + (tmp_path / name).read_text(errors="replace")
                    for name in ("server.log", "client.log")
                )

            deadline = time.monotonic() + 30
            while not (tmp_path / "dns").exists():
                if server.poll() is not None or client.poll() is not None:
                    pytest.fail("DHCP process exited before lease acquisition\n" + diagnostics())
                if time.monotonic() >= deadline:
                    pytest.fail("DHCP lease acquisition timed out\n" + diagnostics())
                time.sleep(0.1)
            assert (tmp_path / "dns").read_text().strip() == "10.77.0.2"
            assert "via 192.0.2.1" in run(lan, "ip", "route", "show", "default")
        assert ping("10.77.0.2")
        if dhcp:
            for address, device in (("10.77.0.2", "wg0"), ("198.51.100.2", "eth0")):
                process = subprocess.Popen(
                    [
                        "ip",
                        "netns",
                        "exec",
                        peer,
                        sys.executable,
                        str(probe),
                        "serve",
                        address,
                        device,
                    ],
                    stdout=subprocess.PIPE,
                    text=True,
                )
                dns_servers.append(process)
                assert process.stdout is not None
                assert process.stdout.readline().strip() == "ready"
            dns_address = (tmp_path / "dns").read_text().strip()
            for transport in ("udp", "tcp"):
                assert resolves(dns_address, transport)
                assert not resolves("198.51.100.2", transport)
            connected_counts = dns_counts()
            assert connected_counts[:2] == baseline[:2]
            assert all(count > 0 for count in connected_counts[2:])
        handshake = run(router, "wg", "show", "wg0", "latest-handshakes").split()
        assert len(handshake) == 2 and int(handshake[1]) > 0
        transfer = run(router, "wg", "show", "wg0", "transfer").split()
        assert len(transfer) == 3 and all(int(value) > 0 for value in transfer[1:])
        run(router, "ip", "link", "set", "wg0", "down")
        assert not ping("10.77.0.2")
        assert not ping("198.51.100.2")
        if dhcp:
            for transport in ("udp", "tcp"):
                assert not resolves("10.77.0.2", transport)
                assert not resolves("198.51.100.2", transport)
            assert dns_counts() == connected_counts
        guard.verify(policy, owner)
        executor.reconcile(commands, policy, routes, 1000, 2000)
        run(router, "ip", "link", "set", "wg0", "up")
        executor.activate_verified(commands, policy, routes, 1000, 2000)
        assert ping("10.77.0.2")
        if dhcp:
            for transport in ("udp", "tcp"):
                assert resolves("10.77.0.2", transport)
                assert not resolves("198.51.100.2", transport)
            recovered_counts = dns_counts()
            assert recovered_counts[:2] == baseline[:2]
            assert all(
                after > before
                for after, before in zip(recovered_counts[2:], connected_counts[2:], strict=True)
            )
        guard.verify(policy, owner)
        executor.deactivate(commands)
        executor.verify(policy, routes, 1000, 2000, active=False)
        assert not ping("198.51.100.2")
    finally:
        for process in dns_servers:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.stdout is not None:
                process.stdout.close()
        if client is not None:
            client.terminate()
            try:
                client.wait(timeout=5)
            except subprocess.TimeoutExpired:
                client.kill()
                client.wait(timeout=5)
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
        for ns in reversed(created):
            subprocess.run(["ip", "netns", "delete", ns], check=True, timeout=15)
