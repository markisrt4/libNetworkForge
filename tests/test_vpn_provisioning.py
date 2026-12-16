"""Tests for private VPN configuration access."""

from dataclasses import replace
from pathlib import Path
from uuid import UUID

import pytest

from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_provisioning import (
    VpnProvisioningError,
    read_private_config,
    vpn_profile_uuid,
)


def test_stable_identity() -> None:
    config = VpnProfileConfig(
        "travel", "wg0", VpnProtocol.WIREGUARD, VpnRole.CLIENT, Path("/etc/vpn/a")
    )
    assert UUID(vpn_profile_uuid(config)).version == 5
    assert vpn_profile_uuid(config) == vpn_profile_uuid(replace(config, interface="wg1"))
    assert vpn_profile_uuid(config) != vpn_profile_uuid(replace(config, name="other"))


def test_private_file(tmp_path: Path) -> None:
    path = tmp_path / "vpn.conf"
    path.write_text("example", encoding="utf-8")
    path.chmod(0o600)
    assert read_private_config(path) == "example"


def test_public_file_rejected(tmp_path: Path) -> None:
    path = tmp_path / "vpn.conf"
    path.write_text("secret", encoding="utf-8")
    path.chmod(0o644)
    with pytest.raises(VpnProvisioningError, match="private owned"):
        read_private_config(path)


def test_symlink_rejected(tmp_path: Path) -> None:
    path = tmp_path / "vpn.conf"
    path.write_text("secret", encoding="utf-8")
    path.chmod(0o600)
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(VpnProvisioningError, match="safely open"):
        read_private_config(link)


@pytest.mark.parametrize("data", [b"", b"\x00", b"x" * (256 * 1024 + 1), b"\xff"])
def test_invalid_content(tmp_path: Path, data: bytes) -> None:
    path = tmp_path / "vpn.conf"
    path.write_bytes(data)
    path.chmod(0o600)
    with pytest.raises(VpnProvisioningError):
        read_private_config(path)
