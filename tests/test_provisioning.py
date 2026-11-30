"""Hardware-independent hotspot provisioning tests."""

from dataclasses import replace
from pathlib import Path

import pytest

from networkforge.provisioning import (
    ProvisioningError,
    profile_uuid,
    read_password,
    render_hotspot,
)
from networkforge.router_config import RouterConfig

CONFIG = Path(__file__).resolve().parents[1] / "config" / "renegade.toml"


def test_profile_is_inactive_and_shared():
    config = RouterConfig.load(CONFIG)
    profile = render_hotspot(config, "test-password")
    assert "autoconnect=false" in profile
    assert "method=shared" in profile
    assert "address1=192.168.8.1/24" in profile
    assert f"uuid={profile_uuid(config)}" in profile


def test_reject_same_interface():
    config = RouterConfig.load(CONFIG)
    config = replace(config, wan=replace(config.wan, interface=config.lan_wifi.interface))
    with pytest.raises(ProvisioningError):
        render_hotspot(config, "test-password")


def test_reject_keyfile_injection():
    config = RouterConfig.load(CONFIG)
    with pytest.raises(ProvisioningError):
        render_hotspot(config, "password\nmethod=manual")


def test_private_password_file(tmp_path):
    path = tmp_path / "password"
    path.write_text("test-password\n")
    path.chmod(0o600)
    assert read_password(path) == "test-password"
    path.chmod(0o644)
    with pytest.raises(ProvisioningError):
        read_password(path)


def test_protected_hotspot_identity():
    config = RouterConfig.load(CONFIG)
    protected = replace(config, vpn=replace(config.vpn, enabled=True, kill_switch=True))
    assert profile_uuid(protected) != profile_uuid(config)
    assert "autoconnect=false" in render_hotspot(protected, "test-password")
