"""! @brief Opt-in OpenVPN certificate and daemon configuration compatibility."""

import os
import shutil
import subprocess
import tempfile
from ipaddress import ip_interface
from pathlib import Path

import pytest

from networkforge.openvpn_server_admin import OpenVpnAdmin
from networkforge.openvpn_server_files import write_runtime_files
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_server_config import VpnServerConfig
from networkforge.vpn_server_policy import ServerAccess
from networkforge.vpn_server_store import ServerStore

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_OPENVPN_TESTS") != "1",
    reason="OpenVPN integration is opt-in",
)


def test_openssl_certificates_and_openvpn_tls_configuration(tmp_path):
    missing = [tool for tool in ("openssl", "openvpn") if not shutil.which(tool)]
    if missing:
        pytest.fail("Missing OpenVPN integration tools: " + ", ".join(missing))
    with tempfile.TemporaryDirectory(dir="/tmp") as temporary:
        store = ServerStore(Path(temporary) / "server")
        admin = OpenVpnAdmin(store)
        profile = VpnProfileConfig(
            "test", "tun-nf", VpnProtocol.OPENVPN, VpnRole.SERVER, store.path
        )
        config = VpnServerConfig(
            profile, 1194, (ip_interface("10.79.0.1/24"), ip_interface("fd79::1/64"))
        )
        admin.install(config, ServerAccess("lo"))
        entry = admin.enroll("client")
        assert entry.certificate is not None
        with store.lock():
            state = admin.load()
        write_runtime_files(tmp_path, state)
        peer = tmp_path / "peer.crt"
        peer.write_text(entry.certificate.pem)
        for purpose, certificate in (("sslserver", "server.crt"), ("sslclient", "peer.crt")):
            subprocess.run(
                ["openssl", "verify", "-purpose", purpose, "-CAfile", "ca.crt", certificate],
                cwd=tmp_path,
                check=True,
                timeout=10,
            )
        rejected = subprocess.run(
            ["openssl", "verify", "-purpose", "sslserver", "-CAfile", "ca.crt", "peer.crt"],
            cwd=tmp_path,
            check=False,
            timeout=10,
        )
        assert rejected.returncode != 0


@pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_KERNEL_TESTS") != "1", reason="Kernel integration is opt-in"
)
def test_encrypted_openvpn_dual_stack_and_revocation(tmp_path):
    import time
    from uuid import uuid4

    if os.geteuid() != 0:
        pytest.fail("OpenVPN namespace integration requires root")
    missing = [
        tool for tool in ("ip", "nft", "openvpn", "openssl", "ping") if not shutil.which(tool)
    ]
    if missing:
        pytest.fail("Missing OpenVPN kernel test tools: " + ", ".join(missing))
    from networkforge.openvpn_server_runtime import firewall_for
    from networkforge.vpn_server_firewall import render_udp_server_firewall

    token = uuid4().hex[:8]
    router, client, lan = (f"nf-ovpn-{token}-{part}" for part in ("r", "c", "l"))
    namespaces = []
    processes = []
    environment = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}

    def command(namespace, *arguments, data=None):
        return subprocess.run(
            ["ip", "netns", "exec", namespace, *arguments],
            input=data,
            text=True,
            capture_output=True,
            check=True,
            timeout=15,
        ).stdout

    def start(namespace, directory, config, log):
        with log.open("w") as output:
            process = subprocess.Popen(
                ["ip", "netns", "exec", namespace, "openvpn", "--config", str(config)],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                cwd=directory,
                env=environment,
                umask=0o077,
            )
        processes.append(process)
        return process

    def stop(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=8)

    def ready(process, logfile, *, seconds=20):
        for _ in range(seconds * 4):
            if (
                "Initialization Sequence Completed" in logfile.read_text()
                or process.poll() is not None
            ):
                return "Initialization Sequence Completed" in logfile.read_text()
            time.sleep(0.25)
        return False

    for directory in ("first", "revoked"):
        (tmp_path / directory).mkdir(mode=0o700)
    first = tmp_path / "first"
    revoked = tmp_path / "revoked"
    server_log = tmp_path / "server.log"
    client_log = tmp_path / "client.log"
    with tempfile.TemporaryDirectory(dir="/tmp") as temporary:
        store = ServerStore(Path(temporary) / "server")
        admin = OpenVpnAdmin(store)
        profile = VpnProfileConfig(
            "test", "tun-nf", VpnProtocol.OPENVPN, VpnRole.SERVER, store.path
        )
        config = VpnServerConfig(
            profile,
            1194,
            (ip_interface("10.79.0.1/24"), ip_interface("fd79::1/64")),
            allow_lan=True,
        )
        from ipaddress import ip_network

        access = ServerAccess(
            "wan0",
            lan="lan0",
            lan_networks=(ip_network("192.168.61.0/24"), ip_network("fd61::/64")),
        )
        admin.install(config, access)
        admin.enroll("device")
        client_profile = tmp_path / "client.ovpn"
        admin.export("device", "198.51.100.1", None, client_profile)
        try:
            for namespace in (router, client, lan):
                subprocess.run(["ip", "netns", "add", namespace], check=True, timeout=10)
                namespaces.append(namespace)
                command(namespace, "ip", "link", "set", "lo", "up")
            for device, remote, addresses in (
                ("wan0", client, ("198.51.100.1/30", "198.51.100.2/30")),
                ("lan0", lan, ("192.168.61.1/24", "192.168.61.2/24")),
            ):
                command(
                    router,
                    "ip",
                    "link",
                    "add",
                    device,
                    "type",
                    "veth",
                    "peer",
                    "name",
                    "eth0",
                    "netns",
                    remote,
                )
                for namespace, interface, address in zip(
                    (router, remote), (device, "eth0"), addresses, strict=True
                ):
                    command(namespace, "ip", "addr", "add", address, "dev", interface)
                    command(namespace, "ip", "link", "set", interface, "up")
            command(router, "ip", "-6", "addr", "add", "fd61::1/64", "dev", "lan0", "nodad")
            command(lan, "ip", "-6", "addr", "add", "fd61::2/64", "dev", "eth0", "nodad")
            command(lan, "ip", "route", "add", "10.79.0.0/24", "via", "192.168.61.1")
            command(lan, "ip", "-6", "route", "add", "fd79::/64", "via", "fd61::1")
            command(
                router, "sysctl", "-w", "net.ipv4.ip_forward=1", "net.ipv6.conf.all.forwarding=1"
            )
            with store.lock():
                state = admin.load()
            firewall = firewall_for(state)
            rules = render_udp_server_firewall(firewall.table, config, access, ipv4_listener=True)
            command(router, "nft", "-f", "-", data=rules)
            write_runtime_files(first, state)
            server_process = start(router, first, first / "server.conf", server_log)
            assert ready(server_process, server_log), server_log.read_text()
            client_process = start(client, tmp_path, client_profile, client_log)
            assert ready(client_process, client_log), (
                client_log.read_text() + server_log.read_text()
            )
            command(client, "ping", "-4", "-c", "2", "-W", "2", "192.168.61.2")
            command(client, "ping", "-6", "-c", "2", "-W", "2", "fd61::2")
            stop(client_process)
            stop(server_process)
            admin.change_peer("device", revoke=True)
            with store.lock():
                write_runtime_files(revoked, admin.load())
            server_process = start(router, revoked, revoked / "server.conf", server_log)
            assert ready(server_process, server_log), server_log.read_text()
            client_process = start(client, tmp_path, client_profile, client_log)
            assert not ready(client_process, client_log, seconds=8), client_log.read_text()
            assert server_process.poll() is None, server_log.read_text()
        finally:
            for process in reversed(processes):
                stop(process)
            for namespace in reversed(namespaces):
                subprocess.run(["ip", "netns", "del", namespace], check=False, timeout=10)
