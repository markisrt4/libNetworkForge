"""! @brief Opt-in encrypted WireGuard kernel integration."""

import os
import shutil
import subprocess
from ipaddress import ip_network
from uuid import uuid4

import pytest

from networkforge.nft_forward_guard import OwnedForwardGuard
from networkforge.vpn_firewall import VpnForwardPolicy
from networkforge.vpn_policy_routes import plan_policy_routes
from networkforge.vpn_route_executor import RouteExecutor
from networkforge.vpn_routes import VpnRoutePlan

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_KERNEL_TESTS") != "1",
    reason="Explicit kernel integration opt-in required",
)


@pytest.mark.parametrize("masquerade", [False, True])
def test_encrypted_wireguard_recovery(masquerade: bool) -> None:
    if os.geteuid() != 0 or not all(shutil.which(t) for t in ("ip", "wg", "nft", "ping")):
        pytest.fail("WireGuard integration requires root, iproute2, wg, nft and ping")
    prefix = f"nf-wg-{uuid4().hex[:8]}"
    router, lan, peer = (f"{prefix}-{suffix}" for suffix in ("r", "l", "p"))
    created: list[str] = []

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
        assert ping("10.77.0.2")
        handshake = run(router, "wg", "show", "wg0", "latest-handshakes").split()
        assert len(handshake) == 2 and int(handshake[1]) > 0
        transfer = run(router, "wg", "show", "wg0", "transfer").split()
        assert len(transfer) == 3 and all(int(value) > 0 for value in transfer[1:])
        run(router, "ip", "link", "set", "wg0", "down")
        assert not ping("10.77.0.2")
        assert not ping("198.51.100.2")
        guard.verify(policy, owner)
        executor.reconcile(commands, policy, routes, 1000, 2000)
        run(router, "ip", "link", "set", "wg0", "up")
        executor.activate_verified(commands, policy, routes, 1000, 2000)
        assert ping("10.77.0.2")
        guard.verify(policy, owner)
        executor.deactivate(commands)
        executor.verify(policy, routes, 1000, 2000, active=False)
        assert not ping("198.51.100.2")
    finally:
        for ns in reversed(created):
            subprocess.run(["ip", "netns", "delete", ns], check=True, timeout=15)
