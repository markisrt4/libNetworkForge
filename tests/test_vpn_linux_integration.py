"""! @brief Opt-in kernel integration checks in a disposable network namespace."""

import os
import shutil
import subprocess
from uuid import uuid4
from ipaddress import ip_network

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
    finally:
        subprocess.run(["ip", "netns", "delete", namespace], check=True, timeout=15)


def test_kernel_policy_routes() -> None:
    if os.geteuid() != 0 or not shutil.which("ip"):
        pytest.fail("Kernel tests require root and iproute2")
    namespace = f"nf-test-{uuid4().hex[:12]}"

    def run(command: tuple[str, ...]) -> str:
        return subprocess.run(
            ["ip", "netns", "exec", namespace, *command],
            capture_output=True, text=True, check=True, timeout=15,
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
        executor.prepare(commands)
        executor.verify(policy, routes, 1000, 2000, active=False)
        executor.activate_verified(commands, policy, routes, 1000, 2000)
        executor.deactivate(commands)
        executor.verify(policy, routes, 1000, 2000, active=False)
    finally:
        subprocess.run(["ip", "netns", "delete", namespace], check=True, timeout=15)
