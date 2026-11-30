"""Tests for ownership and verification of the VPN forwarding guard."""

from uuid import UUID

import pytest

from networkforge.nft_forward_guard import FirewallError, OwnedForwardGuard, owned_rules
from networkforge.vpn_firewall import VpnForwardPolicy

OWNER = UUID(int=1)
POLICY = VpnForwardPolicy("wlan0", "wg0")


def test_install_verifies() -> None:
    calls: list[str] = []
    guard = OwnedForwardGuard(calls.append, lambda: owned_rules(POLICY, OWNER))
    guard.install(POLICY, OWNER)
    assert len(calls) == 1
    assert f"networkforge:{OWNER}" in calls[0]


@pytest.mark.parametrize(
    "actual",
    [
        "",
        owned_rules(POLICY, UUID(int=2)),
        owned_rules(POLICY, OWNER).replace("drop", "accept", 1),
        owned_rules(POLICY, OWNER).replace("priority -10", "priority 10"),
        owned_rules(POLICY, OWNER).replace("wg0", "eth0"),
    ],
)
def test_mismatch_retains_guard(actual: str) -> None:
    calls: list[str] = []
    guard = OwnedForwardGuard(calls.append, lambda: actual)
    with pytest.raises(FirewallError, match="does not match"):
        guard.install(POLICY, OWNER)
    assert len(calls) == 1
    assert "delete" not in calls[0]


def test_read_failure_retains_guard() -> None:
    calls: list[str] = []

    def read() -> str:
        raise FirewallError("Cannot inspect nftables")

    with pytest.raises(FirewallError):
        OwnedForwardGuard(calls.append, read).install(POLICY, OWNER)
    assert len(calls) == 1
