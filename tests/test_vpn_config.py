"""Tests for VPN configuration and runtime status."""

from dataclasses import replace
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path

import pytest

from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_if import VpnState, VpnStatus


def test_profile_defaults() -> None:
    profile = VpnProfileConfig(
        "travel", "wg0", VpnProtocol.WIREGUARD, VpnRole.CLIENT, Path("/etc/vpn/travel.conf")
    )
    assert profile.kill_switch
    assert profile.dns_servers == ()
    assert (
        replace(profile, protocol=VpnProtocol.OPENVPN, role=VpnRole.SERVER).role == VpnRole.SERVER
    )


@pytest.mark.parametrize("interface", ["", "../wg0", "wg 0", "a" * 16])
def test_invalid_interface(interface: str) -> None:
    with pytest.raises(ValueError, match="interface"):
        VpnProfileConfig(
            "travel", interface, VpnProtocol.WIREGUARD, VpnRole.CLIENT, Path("/etc/vpn/a")
        )


def test_relative_path_rejected() -> None:
    with pytest.raises(ValueError, match="absolute"):
        VpnProfileConfig("travel", "wg0", VpnProtocol.WIREGUARD, VpnRole.CLIENT, Path("a.conf"))


def test_dual_stack_dns() -> None:
    servers = (IPv4Address("192.0.2.1"), IPv6Address("2001:db8::1"))
    profile = VpnProfileConfig(
        "travel",
        "wg0",
        VpnProtocol.WIREGUARD,
        VpnRole.CLIENT,
        Path("/etc/vpn/a"),
        dns_servers=servers,
    )
    assert profile.dns_servers == servers


def test_active_does_not_imply_protection() -> None:
    assert not VpnStatus(VpnState.ACTIVE).traffic_protected
