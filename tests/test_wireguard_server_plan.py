"""! @brief Test WireGuard server configuration and rendering."""

import base64
from ipaddress import ip_interface
from pathlib import Path

import pytest

from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_provisioning import VpnProvisioningError
from networkforge.vpn_server_config import VpnServerConfig
from networkforge.wireguard_server_keyfile import render_wireguard_server
from networkforge.wireguard_server_plan import validate_wireguard_server


def _key(number: int) -> str:
    return base64.b64encode(bytes([number]) * 32).decode("ascii")


def _server(path: Path) -> VpnServerConfig:
    return VpnServerConfig(
        VpnProfileConfig("server", "wg-server", VpnProtocol.WIREGUARD, VpnRole.SERVER, path),
        51820,
        (ip_interface("10.80.0.1/24"),),
    )


def _content(allowed: str = "10.80.0.2/32") -> str:
    return (
        f"[Interface]\nPrivateKey={_key(1)}\nAddress=10.80.0.1/24\nListenPort=51820\n"
        f"[Peer]\nPublicKey={_key(2)}\nAllowedIPs={allowed}\n"
    )


@pytest.mark.parametrize("allowed", ["0.0.0.0/0", "10.80.0.0/24", "10.80.0.1/32", "10.81.0.2/32"])
def test_reject_invalid_peer(tmp_path: Path, allowed: str) -> None:
    with pytest.raises(VpnProvisioningError):
        validate_wireguard_server(_server(tmp_path / "server.conf"), _content(allowed))


def test_render_inactive_server(tmp_path: Path) -> None:
    path = tmp_path / "server.conf"
    path.write_text(_content(), encoding="utf-8")
    path.chmod(0o600)
    result = render_wireguard_server(_server(path))
    assert "autoconnect=false" in result
    assert "listen-port=51820" in result
    assert "peer-routes=false" in result
    assert "never-default=true" in result


def test_reject_mismatched_port(tmp_path: Path) -> None:
    with pytest.raises(VpnProvisioningError):
        validate_wireguard_server(
            _server(tmp_path / "server.conf"), _content().replace("51820", "51821")
        )
