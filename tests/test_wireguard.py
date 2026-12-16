"""Tests for WireGuard parsing and inactive profile rendering."""

import base64
from pathlib import Path

import pytest

from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_provisioning import VpnProvisioningError
from networkforge.wireguard_config import parse_wireguard
from networkforge.wireguard_keyfile import render_wireguard

PRIVATE = base64.b64encode(bytes(range(32))).decode()
PUBLIC = base64.b64encode(bytes(range(1, 33))).decode()
CONFIG = f"""[Interface]
PrivateKey = {PRIVATE}
Address = 10.0.0.2/24, fd00::2/64
[Peer]
PublicKey = {PUBLIC}
AllowedIPs = 0.0.0.0/0, ::/0
Endpoint = vpn.example.org:51820
PersistentKeepalive = 25
"""


def test_parse_dual_stack() -> None:
    tunnel = parse_wireguard(CONFIG)
    assert len(tunnel.addresses) == 2
    assert len(tunnel.peers[0].allowed_ips) == 2
    assert tunnel.peers[0].keepalive == 25
    assert PRIVATE not in repr(tunnel)


@pytest.mark.parametrize(
    "directive",
    ["PostUp = echo unsafe", "PostDown = echo unsafe", "Table = auto", "DNS = 1.1.1.1"],
)
def test_reject_unsupported(directive: str) -> None:
    with pytest.raises(VpnProvisioningError):
        parse_wireguard(CONFIG.replace("[Peer]", directive + "\n[Peer]"))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (PRIVATE, "invalid"),
        ("10.0.0.2/24", "invalid"),
        ("0.0.0.0/0", "10.0.0.1/24"),
        ("51820", "65536"),
        ("PersistentKeepalive = 25", "PersistentKeepalive = -1"),
    ],
)
def test_reject_invalid(old: str, new: str) -> None:
    with pytest.raises(VpnProvisioningError):
        parse_wireguard(CONFIG.replace(old, new))


def test_duplicate_peer_rejected() -> None:
    with pytest.raises(VpnProvisioningError):
        parse_wireguard(CONFIG + CONFIG[CONFIG.index("[Peer]") :])


def test_render_inactive() -> None:
    profile = VpnProfileConfig(
        "travel", "wg0", VpnProtocol.WIREGUARD, VpnRole.CLIENT, Path("/etc/vpn/a")
    )
    rendered = render_wireguard(profile, CONFIG)
    assert "autoconnect=false" in rendered
    assert "peer-routes=false" in rendered
    assert rendered.count("never-default=true") == 2
    assert f"[wireguard-peer.{PUBLIC}]" in rendered
    assert "address1=fd00::2/64" in rendered
