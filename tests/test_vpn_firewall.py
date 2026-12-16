"""Tests for the isolated VPN forwarding guard."""

import pytest

from networkforge.nft_forward_guard import FirewallError, NftForwardGuard
from networkforge.vpn_firewall import VpnForwardPolicy, render_forward_guard


def test_dual_stack_guard() -> None:
    rules = render_forward_guard(VpnForwardPolicy("wlan0", "wg0"))
    assert "table inet networkforge_vpn" in rules
    assert 'iifname "wlan0" oifname != "wg0" drop' in rules
    assert 'oifname "wlan0" iifname != "wg0" drop' in rules
    assert "ct state != { established, related } drop" in rules
    assert "flush" not in rules


@pytest.mark.parametrize("interface", ["", "bad name", 'bad"name', "a" * 16, "wg0"])
def test_invalid_lan(interface: str) -> None:
    with pytest.raises(ValueError):
        VpnForwardPolicy(interface, "wg0")


def test_atomic_install() -> None:
    calls: list[str] = []
    NftForwardGuard(calls.append).install(VpnForwardPolicy("wlan0", "wg0"))
    assert len(calls) == 1
    assert calls[0].startswith("create table inet networkforge_vpn\n")


def test_install_failure_propagates() -> None:
    def fail(rules: str) -> None:
        raise FirewallError("transaction failed")

    with pytest.raises(FirewallError):
        NftForwardGuard(fail).install(VpnForwardPolicy("wlan0", "wg0"))
