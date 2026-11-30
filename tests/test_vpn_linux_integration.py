"""! @brief Opt-in kernel integration checks in a disposable network namespace."""

import os
import shutil
import subprocess
from uuid import uuid4

import pytest

from networkforge.nft_forward_guard import OwnedForwardGuard
from networkforge.vpn_firewall import VpnForwardPolicy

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
