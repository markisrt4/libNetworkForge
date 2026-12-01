"""! @brief Opt-in kernel integration checks in a disposable network namespace."""

import json
import os
import shutil
import subprocess
import sys
from contextlib import nullcontext
from ipaddress import ip_network
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from networkforge.nft_forward_guard import FirewallError, OwnedForwardGuard
from networkforge.vpn_client_lifecycle import ClientLifecycle
from networkforge.vpn_client_plan import ClientPlan
from networkforge.vpn_client_runtime import ClientRuntime
from networkforge.vpn_firewall import VpnForwardPolicy
from networkforge.vpn_policy_routes import plan_policy_routes
from networkforge.vpn_route_executor import RouteExecutor
from networkforge.vpn_routes import VpnRoutePlan
from networkforge.vpn_service import recover_protection

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_KERNEL_TESTS") != "1",
    reason="Explicit kernel integration opt-in required",
)


def test_kernel_guard_round_trip() -> None:
    if os.geteuid() != 0 or not all(shutil.which(tool) for tool in ("ip", "nft")):
        pytest.fail("Kernel tests require root, iproute2 and nftables")
    namespace = f"nf-test-{uuid4().hex[:12]}"

    def run(*args: str, rules: str | None = None) -> str:
        return subprocess.run(
            ["ip", "netns", "exec", namespace, *args],
            input=rules,
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        ).stdout

    subprocess.run(["ip", "netns", "add", namespace], check=True, timeout=15)
    try:
        guard = OwnedForwardGuard(
            lambda rules: run("nft", "-f", "-", rules=rules),
            lambda: run("nft", "--json", "--numeric", "list", "table", "inet", "networkforge_vpn"),
        )
        policy = VpnForwardPolicy("lan0", "wg0", protect_dns=True)
        owner = uuid4()
        guard.install(policy, owner)
        guard.verify(policy, owner)
        run("nft", "add", "rule", "inet", "networkforge_vpn", "forward_guard", "accept")
        with pytest.raises(FirewallError):
            guard.verify(policy, owner)
    finally:
        subprocess.run(["ip", "netns", "delete", namespace], check=True, timeout=15)


@pytest.mark.parametrize("interrupted", [False, True])
def test_kernel_policy_routes(interrupted: bool) -> None:
    if os.geteuid() != 0 or not shutil.which("ip"):
        pytest.fail("Kernel tests require root and iproute2")
    namespace = f"nf-test-{uuid4().hex[:12]}"

    def run(command: tuple[str, ...]) -> str:
        return subprocess.run(
            ["ip", "netns", "exec", namespace, *command],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        ).stdout

    subprocess.run(["ip", "netns", "add", namespace], check=True, timeout=15)
    try:
        for interface in ("lan0", "wg0", "wan0"):
            run(("ip", "link", "add", interface, "type", "dummy"))
            run(("ip", "link", "set", interface, "up"))
        for family in ("-4", "-6"):
            run(("ip", family, "route", "add", "default", "dev", "wan0"))
        policy = VpnForwardPolicy("lan0", "wg0")
        routes = VpnRoutePlan("wg0", (ip_network("0.0.0.0/0"), ip_network("::/0")))
        commands = plan_policy_routes(policy, routes, 1000, 2000)
        executor = RouteExecutor(run)
        executor.require_unused(1000, 2000)
        if interrupted:
            run(commands.prepare[0])
            executor.reconcile(commands, policy, routes, 1000, 2000)
        else:
            executor.prepare(commands)
        executor.verify(policy, routes, 1000, 2000, active=False)
        executor.activate_verified(commands, policy, routes, 1000, 2000)
        executor.deactivate(commands)
        executor.verify(policy, routes, 1000, 2000, active=False)
    finally:
        subprocess.run(["ip", "netns", "delete", namespace], check=True, timeout=15)


@pytest.mark.parametrize("family", ["-4", "-6"])
@pytest.mark.parametrize("flush_guard", [False, True])
def test_kernel_packet_guard(family: str, flush_guard: bool) -> None:
    if os.geteuid() != 0 or not all(shutil.which(tool) for tool in ("ip", "nft", "ping")):
        pytest.fail("Packet tests require root, iproute2, nftables and ping")
    prefix = f"nf-{uuid4().hex[:8]}"
    router, lan, wan, vpn = (f"{prefix}-{name}" for name in ("r", "l", "w", "v"))
    created: list[str] = []

    def run(namespace: str, *args: str, rules: str | None = None) -> str:
        return subprocess.run(
            ["ip", "netns", "exec", namespace, *args],
            input=rules,
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        ).stdout

    def ping(address: str, source: str = lan) -> bool:
        return (
            subprocess.run(
                ["ip", "netns", "exec", source, "ping", family, "-c", "1", "-W", "1", address],
                capture_output=True,
                check=False,
                timeout=5,
            ).returncode
            == 0
        )

    try:
        for namespace in (router, lan, wan, vpn):
            subprocess.run(["ip", "netns", "add", namespace], check=True, timeout=15)
            created.append(namespace)
            run(namespace, "sysctl", "-w", "net.ipv6.conf.all.accept_dad=0")
            run(namespace, "sysctl", "-w", "net.ipv6.conf.default.accept_dad=0")
        for index, (interface, peer, subnet) in enumerate(
            (
                ("lan0", lan, "192.0.2"),
                ("wan0", wan, "198.51.100"),
                ("wg0", vpn, "203.0.113"),
            ),
            start=1,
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
                peer,
            )
            run(router, "ip", "addr", "add", f"{subnet}.1/24", "dev", interface)
            run(router, "ip", "link", "set", interface, "up")
            run(peer, "ip", "addr", "add", f"{subnet}.2/24", "dev", "eth0")
            run(peer, "ip", "link", "set", "eth0", "up")
            run(peer, "ip", "route", "add", "default", "via", f"{subnet}.1")
            run(
                router,
                "ip",
                "-6",
                "addr",
                "add",
                f"2001:db8:{index}::1/64",
                "dev",
                interface,
                "nodad",
            )
            run(peer, "ip", "-6", "addr", "add", f"2001:db8:{index}::2/64", "dev", "eth0", "nodad")
            run(peer, "ip", "-6", "route", "add", "default", "via", f"2001:db8:{index}::1")
        run(router, "sysctl", "-w", "net.ipv4.ip_forward=1")
        run(router, "sysctl", "-w", "net.ipv6.conf.all.forwarding=1")
        wan_address = "198.51.100.2" if family == "-4" else "2001:db8:2::2"
        vpn_address = "203.0.113.2" if family == "-4" else "2001:db8:3::2"
        lan_address = "192.0.2.2" if family == "-4" else "2001:db8:1::2"
        assert ping(wan_address), (
            run(router, "ip", family, "addr", "show"),
            run(router, "ip", family, "route", "show"),
            run(lan, "ip", family, "route", "show"),
            run(wan, "ip", family, "route", "show"),
        )
        assert ping(vpn_address), {
            "router_links": run(router, "ip", "link", "show"),
            "router_rules": run(router, "ip", family, "rule", "show"),
            "router_routes": run(router, "ip", family, "route", "show", "table", "all"),
            "router_neighbors": run(router, "ip", family, "neigh", "show"),
            "vpn_addresses": run(vpn, "ip", family, "addr", "show"),
            "vpn_routes": run(vpn, "ip", family, "route", "show"),
            "firewall": run(router, "nft", "list", "ruleset"),
        }
        policy = VpnForwardPolicy("lan0", "wg0", protect_dns=True)

        def write_guard(rules: str) -> None:
            try:
                run(router, "nft", "-f", "-", rules=rules)
            except (OSError, subprocess.SubprocessError):
                raise FirewallError("Cannot install nftables guard") from None

        def read_guard() -> str:
            try:
                return run(
                    router,
                    "nft",
                    "--json",
                    "--numeric",
                    "list",
                    "table",
                    "inet",
                    "networkforge_vpn",
                )
            except (OSError, subprocess.SubprocessError):
                raise FirewallError("Cannot verify nftables table") from None

        guard = OwnedForwardGuard(write_guard, read_guard)
        owner = uuid4()
        guard.install(policy, owner)
        # Observe actual DNS packets after the production hooks.
        run(
            router,
            "nft",
            "-f",
            "-",
            rules="""
table inet nf_dns_probe {
    chain input_probe {
        type filter hook input priority -9; policy accept;
        iifname "lan0" udp dport 53 counter
        iifname "lan0" tcp dport 53 counter
    }
    chain output_probe {
        type filter hook output priority -9; policy accept;
        oifname "wan0" udp dport 53 counter
        oifname "wan0" tcp dport 53 counter
        oifname "wg0" udp dport 53 counter
        oifname "wg0" tcp dport 53 counter
    }
}
""",
        )
        # A UDP datagram or TCP SYN is sufficient to exercise the firewall.
        probe = """
import errno
import socket
import sys

with socket.socket(int(sys.argv[1]), int(sys.argv[2])) as sock:
    sock.settimeout(0.5)
    address = (sys.argv[3], 53)
    try:
        if sock.type == socket.SOCK_DGRAM:
            sock.sendto(b"probe", address)
        else:
            sock.connect_ex(address)
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.EACCES):
            raise
"""
        af = "2" if family == "-4" else "10"
        router_address = "192.0.2.1" if family == "-4" else "2001:db8:1::1"
        for socket_type in ("1", "2"):
            for source, address in (
                (lan, router_address),
                (router, wan_address),
                (router, vpn_address),
            ):
                run(source, sys.executable, "-c", probe, af, socket_type, address)
        inventory = json.loads(run(router, "nft", "-j", "list", "table", "inet", "nf_dns_probe"))
        counts = [
            expr["counter"]["packets"]
            for item in inventory["nftables"]
            for expr in item.get("rule", {}).get("expr", [])
            if "counter" in expr
        ]
        assert counts[:4] == [0, 0, 0, 0]
        assert len(counts) == 6 and all(count > 0 for count in counts[4:])
        # Diagnostic counters are isolated from the production guard.
        diagnostic = """
table inet nf_debug {
    chain before_guard {
        type filter hook forward priority -11; policy accept;
        iifname "wg0" ct state established counter
        iifname "wg0" ct state related counter
        iifname "wg0" ct state new counter
        iifname "wg0" ct state invalid counter
        iifname "wg0" ct state untracked counter
        iifname "lan0" counter
    }
    chain after_guard {
        type filter hook forward priority -9; policy accept;
        iifname "wg0" counter
        iifname "lan0" counter
    }
}
"""
        try:
            run(router, "nft", "-f", "-", rules=diagnostic)
        except subprocess.CalledProcessError as exc:
            pytest.fail(f"Diagnostic nftables installation failed: {exc.stderr}")
        connected = ping(vpn_address)
        assert connected, run(router, "nft", "list", "ruleset")
        assert not ping(lan_address, vpn)
        routes = VpnRoutePlan("wg0", (ip_network("0.0.0.0/0"), ip_network("::/0")))
        commands = plan_policy_routes(policy, routes, 1000, 2000)
        executor = RouteExecutor(lambda command: run(router, *command))
        executor.require_unused(1000, 2000)
        executor.prepare(commands)
        assert not ping(vpn_address)
        executor.activate_verified(commands, policy, routes, 1000, 2000)
        assert ping(vpn_address), {
            "router_links": run(router, "ip", "link", "show"),
            "router_rules": run(router, "ip", family, "rule", "show"),
            "router_routes": run(router, "ip", family, "route", "show", "table", "all"),
            "router_neighbors": run(router, "ip", family, "neigh", "show"),
            "vpn_addresses": run(vpn, "ip", family, "addr", "show"),
            "vpn_routes": run(vpn, "ip", family, "route", "show"),
            "firewall": run(router, "nft", "list", "ruleset"),
        }
        assert not ping(wan_address)
        if flush_guard:
            # Simulate an external nftables reload while policy routing remains.
            run(router, "nft", "flush", "ruleset")
            assert not ping(wan_address)
            assert ping(vpn_address)
        run(router, "ip", "link", "set", "wg0", "down")
        assert not ping(vpn_address)
        assert not ping(wan_address)
        run(router, "ip", "link", "set", "wg0", "up")

        # Link restoration alone must not bypass the kill switch.
        assert not ping(vpn_address)
        assert not ping(wan_address)

        # Restore the simulated tunnel's address configuration.
        run(
            router,
            "ip",
            "-6",
            "addr",
            "replace",
            "2001:db8:3::1/64",
            "dev",
            "wg0",
            "nodad",
        )

        if flush_guard:
            # Exercise the production recovery path with real kernel backends.
            coordinator = ClientLifecycle(
                guard,
                executor,
                nullcontext,
                lambda: None,
                lambda: run(router, "ip", "link", "set", "wg0", "down"),
                lambda: None,
            )
            runtime = ClientRuntime(coordinator, MagicMock(), owner)
            plan = ClientPlan(policy, routes, commands, 1000, 2000)
            # A foreign owner must survive a failed recovery transaction unchanged.
            foreign_owner = uuid4()
            guard.install(policy, foreign_owner)
            before = json.loads(read_guard())
            with pytest.raises(FirewallError):
                recover_protection(runtime, plan)
            assert json.loads(read_guard()) == before
            guard.verify(policy, foreign_owner)
            assert not ping(vpn_address)
            assert not ping(wan_address)

            # Only the test administrator removes the foreign table.
            run(router, "nft", "delete", "table", "inet", "networkforge_vpn")
            recover_protection(runtime, plan)
            guard.verify(policy, owner)
            assert not ping(wan_address)
            run(router, "ip", "link", "set", "wg0", "up")
            run(
                router,
                "ip",
                "-6",
                "addr",
                "replace",
                "2001:db8:3::1/64",
                "dev",
                "wg0",
                "nodad",
            )

        # Exercise production reconciliation after kernel route loss.
        executor.reconcile(commands, policy, routes, 1000, 2000)

        executor.verify(policy, routes, 1000, 2000, active=False)
        executor.activate_verified(commands, policy, routes, 1000, 2000)

        assert ping(vpn_address), {
            "router_links": run(router, "ip", "link", "show"),
            "router_rules": run(router, "ip", family, "rule", "show"),
            "router_routes": run(router, "ip", family, "route", "show", "table", "all"),
            "router_neighbors": run(router, "ip", family, "neigh", "show"),
            "vpn_addresses": run(vpn, "ip", family, "addr", "show"),
            "vpn_routes": run(vpn, "ip", family, "route", "show"),
            "firewall": run(router, "nft", "list", "ruleset"),
        }
        assert not ping(wan_address)
        executor.deactivate(commands)
        executor.verify(policy, routes, 1000, 2000, active=False)
        assert not ping(vpn_address)
        assert not ping(wan_address)
    finally:
        for namespace in reversed(created):
            subprocess.run(["ip", "netns", "delete", namespace], check=True, timeout=15)
