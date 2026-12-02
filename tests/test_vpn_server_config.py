"""! @brief Regression tests for shared server and peer configuration."""

from ipaddress import ip_address, ip_interface
from pathlib import Path

import pytest

from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_server_config import VpnServerConfig
from networkforge.vpn_server_peer import VpnServerPeer, validate_server_peers


def _server() -> VpnServerConfig:
    return VpnServerConfig(
        VpnProfileConfig("server", "wg-server", VpnProtocol.WIREGUARD, VpnRole.SERVER,
                         Path("/etc/server.conf")),
        51820,
        (ip_interface("10.80.0.1/24"), ip_interface("fd80::1/64")),
    )


def test_default_permissions() -> None:
    server = _server()
    assert not server.allow_lan
    assert not server.allow_internet
    assert not server.allow_peer_forwarding


def test_dual_stack_peer() -> None:
    validate_server_peers(
        _server(),
        (VpnServerPeer("phone", (ip_address("10.80.0.2"), ip_address("fd80::2"))),),
    )


@pytest.mark.parametrize("address", ["10.80.0.0", "10.80.0.1", "10.80.0.255", "10.81.0.2"])
def test_unusable_peer_address(address: str) -> None:
    with pytest.raises(ValueError):
        validate_server_peers(_server(), (VpnServerPeer("phone", (ip_address(address),)),))


def test_duplicate_peer_address() -> None:
    address = (ip_address("10.80.0.2"),)
    with pytest.raises(ValueError):
        validate_server_peers(
            _server(), (VpnServerPeer("phone", address), VpnServerPeer("laptop", address))
        )


def test_duplicate_peer_name() -> None:
    with pytest.raises(ValueError):
        validate_server_peers(
            _server(),
            (
                VpnServerPeer("phone", (ip_address("10.80.0.2"),)),
                VpnServerPeer("phone", (ip_address("10.80.0.3"),)),
            ),
        )
