"""Tests for protected WireGuard client preflight."""

from dataclasses import replace
from ipaddress import IPv4Address, IPv4Interface, IPv4Network
from pathlib import Path

import pytest

from networkforge.vpn_client_plan import plan_protected_client
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_firewall import render_forward_guard
from networkforge.vpn_provisioning import VpnProvisioningError
from networkforge.wireguard_config import WireGuardConfig, WireGuardPeer

PROFILE = VpnProfileConfig(
    "client",
    "wg0",
    VpnProtocol.WIREGUARD,
    VpnRole.CLIENT,
    Path("/vpn.conf"),
    dns_servers=(IPv4Address("10.0.0.1"),),
)
PEER = WireGuardPeer("unused", (IPv4Network("0.0.0.0/0"),), endpoint="192.0.2.1:51820")
TUNNEL = WireGuardConfig("unused", (IPv4Interface("10.0.0.2/24"),), (PEER,))


def test_protected_plan() -> None:
    plan = plan_protected_client(PROFILE, TUNNEL, "wlan0", 1000, 2000)
    assert plan.firewall.protect_dns
    assert plan.firewall.masquerade_ipv4
    assert len(plan.commands.prepare) == 2
    rules = render_forward_guard(plan.firewall)
    assert 'iifname "wlan0" oifname "wg0" meta nfproto ipv4 masquerade' in rules
    for protocol in ("udp", "tcp"):
        assert f'iifname "wlan0" {protocol} dport 53 drop' in rules
        assert f'oifname != "wg0" {protocol} dport 53 drop' in rules


@pytest.mark.parametrize("endpoint", ["vpn.example.com:51820", "127.0.0.1:51820", "0.0.0.0:1"])
def test_invalid_endpoint(endpoint: str) -> None:
    tunnel = replace(TUNNEL, peers=(replace(PEER, endpoint=endpoint),))
    with pytest.raises(VpnProvisioningError):
        plan_protected_client(PROFILE, tunnel, "wlan0", 1000, 2000)


@pytest.mark.parametrize(
    "profile",
    [
        replace(PROFILE, kill_switch=False),
        replace(PROFILE, dns_servers=()),
        replace(PROFILE, dns_servers=(IPv4Address("127.0.0.1"),)),
        replace(PROFILE, dns_servers=(IPv4Address("169.254.1.1"),)),
    ],
)
def test_invalid_protection(profile: VpnProfileConfig) -> None:
    with pytest.raises(VpnProvisioningError):
        plan_protected_client(profile, TUNNEL, "wlan0", 1000, 2000)
