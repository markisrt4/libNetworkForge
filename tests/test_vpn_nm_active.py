"""Opt-in active NetworkManager WireGuard acceptance on a disposable VM."""

import os
import shutil
import subprocess
from ipaddress import IPv4Address
from pathlib import Path
from uuid import uuid4

import pytest

from networkforge.nft_forward_guard import OwnedForwardGuard
from networkforge.profile_lifecycle import ProfileLifecycle, run_nmcli
from networkforge.profile_store import ProfileStore
from networkforge.vpn_client_plan import plan_protected_client
from networkforge.vpn_client_runtime import compose_client
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_dhcp_runtime import DhcpRuntime
from networkforge.vpn_dhcp_store import DhcpDnsStore
from networkforge.vpn_nm_runtime import ManagedTunnelRuntime
from networkforge.vpn_provisioning import vpn_profile_uuid
from networkforge.vpn_route_executor import RouteExecutor
from networkforge.wireguard_config import parse_wireguard

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_NM_ACTIVE_TESTS") != "1",
    reason="Explicit active NetworkManager acceptance opt-in required",
)


@pytest.mark.parametrize("coordinated", [False, True])
def test_managed_encrypted_tunnel(tmp_path: Path, coordinated: bool) -> None:
    if os.geteuid() != 0 or not all(shutil.which(t) for t in ("nmcli", "ip", "wg", "ping")):
        pytest.fail("Active acceptance requires root, nmcli, ip, wg and ping")

    def run(*args: str, data: str | None = None) -> str:
        return subprocess.run(
            args, input=data, capture_output=True, text=True, check=True, timeout=20
        ).stdout.strip()

    if coordinated and os.environ.get("NETWORKFORGE_NM_COORDINATED_TESTS") != "1":
        pytest.skip("Explicit dedicated VM firewall acceptance opt-in required")
    if coordinated and not shutil.which("udevadm"):
        pytest.fail("Coordinated acceptance requires udevadm")
    if coordinated and not shutil.which("nft"):
        pytest.fail("Coordinated acceptance requires nftables")
    token = uuid4().hex[:8]
    ns = "nf-peer-" + token
    wan = "nw" + token
    interface = "nt" + token
    source = tmp_path / "source.conf"
    profile = VpnProfileConfig(
        "test-" + token,
        interface,
        VpnProtocol.WIREGUARD,
        VpnRole.CLIENT,
        source,
        dns_servers=(IPv4Address("198.19.253.2"),),
    )
    identifier = vpn_profile_uuid(profile)
    store = ProfileStore(Path("/run/NetworkManager/system-connections"))
    lifecycle = ProfileLifecycle(store)
    tunnel = ManagedTunnelRuntime(lifecycle, profile)
    # Refuse overlapping test networks before making any host changes.
    for address in ("198.18.253.2", "198.19.253.2"):
        route = run("ip", "-4", "route", "get", address)
        if " via " not in route:
            pytest.fail("Test subnet already has a directly connected route")
    defaults = run("ip", "-4", "route", "show", "default")
    defaults6 = run("ip", "-6", "route", "show", "default")
    assert identifier not in lifecycle._uuids()
    assert not store.path_for(profile).exists()
    assert not Path("/sys/class/net", wan).exists()
    assert not Path("/sys/class/net", interface).exists()
    guard = OwnedForwardGuard()
    routing = RouteExecutor()
    lan = "nl" + token
    plan = None
    dhcp_directory = tmp_path / "dhcp"
    dhcp_directory.mkdir(mode=0o700)
    dhcp_store = DhcpDnsStore(dhcp_directory, dedicated_host=True)

    def lan_active() -> bool:
        state = run("ip", "-o", "link", "show", "dev", lan)
        active = "UP" in state.split("<", 1)[1].split(">", 1)[0].split(",")
        return active

    def start_lan() -> None:
        run("ip", "link", "set", lan, "up")

    def stop_lan() -> None:
        run("ip", "link", "set", lan, "down")

    dhcp = DhcpRuntime(
        dhcp_store,
        lan_active,
        start_lan,
        stop_lan,
    )
    runtime = compose_client(lifecycle, profile, guard, routing, dhcp if coordinated else None)
    if coordinated:
        assert "networkforge_vpn" not in run("nft", "list", "tables")
        routing.require_unused(1000, 2000)
    run("ip", "netns", "add", ns)
    try:
        run("ip", "link", "add", wan, "type", "veth", "peer", "name", "eth0", "netns", ns)
        run_nmcli(["device", "set", wan, "managed", "no"])
        run("ip", "addr", "add", "198.18.253.1/30", "dev", wan)
        run("ip", "link", "set", wan, "up")
        run("ip", "-n", ns, "addr", "add", "198.18.253.2/30", "dev", "eth0")
        run("ip", "-n", ns, "link", "set", "eth0", "up")
        run("ip", "-n", ns, "link", "set", "lo", "up")
        run("ip", "-n", ns, "link", "add", "wg0", "type", "wireguard")
        run("ip", "-n", ns, "addr", "add", "198.19.253.2/30", "dev", "wg0")
        private = run("wg", "genkey")
        public = run("wg", "pubkey", data=private + "\n")
        peer_private = run("wg", "genkey")
        peer_public = run("wg", "pubkey", data=peer_private + "\n")
        run(
            "ip",
            "netns",
            "exec",
            ns,
            "wg",
            "set",
            "wg0",
            "private-key",
            "/dev/stdin",
            "listen-port",
            "51820",
            "peer",
            public,
            "allowed-ips",
            "198.19.253.1/32",
            data=peer_private + "\n",
        )
        run("ip", "-n", ns, "link", "set", "wg0", "up")
        source.touch(mode=0o600, exist_ok=False)
        source.write_text(
            f"[Interface]\nPrivateKey = {private}\nAddress = 198.19.253.1/30\n"
            f"[Peer]\nPublicKey = {peer_public}\nAllowedIPs = 0.0.0.0/0\n"
            "Endpoint = 198.18.253.2:51820\n"
        )
        lifecycle.install(profile)
        if coordinated:
            run(
                "ip",
                "link",
                "add",
                lan,
                "type",
                "veth",
                "peer",
                "name",
                "lanpeer",
                "netns",
                ns,
            )
            run_nmcli(["device", "set", lan, "managed", "no"])
            # Complete asynchronous device initialization before staging DHCP.
            run("udevadm", "settle", "--timeout=15")
            run("ip", "link", "set", lan, "down")
            assert not lan_active()
            plan = plan_protected_client(
                profile, parse_wireguard(source.read_text()), lan, 1000, 2000
            )
            runtime.coordinator.start(plan, runtime.owner)
            assert lan_active()
            dhcp_store.verify(plan, runtime.owner)
            assert runtime.status(plan).traffic_protected
            run("ping", "-4", "-I", interface, "-c", "2", "-W", "3", "198.19.253.2")
            runtime.coordinator.stop(plan, runtime.owner)
            assert not lan_active()
            dhcp_store.verify(plan, runtime.owner)
            assert runtime.status(plan).traffic_protected
            runtime.coordinator.resume(plan, runtime.owner)
            assert lan_active()
            assert runtime.status(plan).traffic_protected
            runtime.coordinator.recover(plan, runtime.owner)
            assert not lan_active()
            dhcp_store.remove(plan, runtime.owner)
            assert not tunnel.is_active()
            guard.verify(plan.firewall, runtime.owner)
        else:
            with store.lifecycle_lock():
                tunnel.start()
                assert tunnel.is_active()
                assert "198.19.253.1/30" in run("ip", "-4", "addr", "show", "dev", interface)
                assert run("ip", "-4", "route", "show", "default") == defaults
                assert run("ip", "-6", "route", "show", "default") == defaults6
                run("ping", "-4", "-I", interface, "-c", "2", "-W", "3", "198.19.253.2")
                handshake = run("wg", "show", interface, "latest-handshakes").split()
                assert len(handshake) == 2 and int(handshake[1]) > 0
                tunnel.stop()
                assert not tunnel.is_active()
    finally:
        try:
            if identifier in lifecycle._uuids():
                with store.lifecycle_lock():
                    tunnel.stop()
                lifecycle.remove(profile)
        finally:
            try:
                if plan is not None:
                    if Path("/sys/class/net", lan).exists():
                        stop_lan()
                        assert not lan_active()
                    if Path("/sys/class/net", interface).exists():
                        pytest.fail("Tunnel remains present; retain protection")
                    if "table inet networkforge_vpn" in run("nft", "list", "tables").splitlines():
                        guard.verify(plan.firewall, runtime.owner)
                        routing.reconcile(
                            plan.commands,
                            plan.firewall,
                            plan.routes,
                            plan.table,
                            plan.priority,
                        )
                        for command in plan.commands.prepare:
                            run(*command[:3], "del", *command[4:])
                        routing.require_unused(plan.table, plan.priority)
                        run("nft", "delete", "table", "inet", "networkforge_vpn")
            finally:
                try:
                    if Path("/sys/class/net", lan).exists():
                        run("ip", "link", "delete", lan)
                    if Path("/sys/class/net", wan).exists():
                        run("ip", "link", "delete", wan)
                finally:
                    run("ip", "netns", "delete", ns)
                    source.unlink(missing_ok=True)
    if coordinated:
        routing.require_unused(1000, 2000)
        assert "table inet networkforge_vpn" not in run("nft", "list", "tables").splitlines()
    assert run("ip", "-4", "route", "show", "default") == defaults
    assert run("ip", "-6", "route", "show", "default") == defaults6
