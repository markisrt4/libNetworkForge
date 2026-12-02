"""! @brief Test deterministic peer allocation and exhaustion."""

from ipaddress import ip_address, ip_interface
from pathlib import Path

import pytest

from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_peer_allocation import allocate_peer
from networkforge.vpn_server_config import VpnServerConfig


def test_allocate_and_exhaust() -> None:
    server = VpnServerConfig(
        VpnProfileConfig("server", "wg-server", VpnProtocol.WIREGUARD, VpnRole.SERVER,
                         Path("/etc/server.conf")),
        51820,
        (ip_interface("10.80.0.1/30"),),
    )
    peer = allocate_peer(server, (), "phone")
    assert peer.addresses == (ip_address("10.80.0.2"),)
    with pytest.raises(ValueError, match="exhausted"):
        allocate_peer(server, (peer,), "laptop")
    with pytest.raises(ValueError, match="Duplicate"):
        allocate_peer(server, (peer,), "phone")
