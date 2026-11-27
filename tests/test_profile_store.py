"""Exercise keyfile management without touching host networking."""

import os
from dataclasses import replace
from pathlib import Path

import pytest

from networkforge.profile_store import ProfileStore, _publish_no_replace
from networkforge.provisioning import ProvisioningError
from networkforge.router_config import RouterConfig


@pytest.fixture
def config(tmp_path):
    source = Path(__file__).resolve().parents[1] / "config" / "renegade.toml"
    config = RouterConfig.load(source)
    password = tmp_path / "password"
    password.write_text("test-password")
    password.chmod(0o600)
    return replace(config, lan_wifi=replace(config.lan_wifi, password_file=password))


def test_install_remove_idempotent(tmp_path, config):
    store = ProfileStore(tmp_path)
    path = store.install(config)
    assert path.stat().st_mode & 0o777 == 0o600
    assert store.install(config) == path
    assert store.remove(config)
    assert not store.remove(config)


def test_unmanaged_profile_preserved(tmp_path, config):
    store = ProfileStore(tmp_path)
    path = store.path_for(config)
    path.write_text("unmanaged")
    path.chmod(0o600)
    with pytest.raises(ProvisioningError):
        store.install(config)
    with pytest.raises(ProvisioningError):
        store.remove(config)
    assert path.read_text() == "unmanaged"


def test_changed_profile_requires_explicit_removal(tmp_path, config):
    store = ProfileStore(tmp_path)
    path = store.install(config)
    original = path.read_text()
    changed = replace(config, lan_wifi=replace(config.lan_wifi, ssid="Changed"))
    with pytest.raises(ProvisioningError):
        store.install(changed)
    assert path.read_text() == original


def test_symlink_is_not_followed(tmp_path, config):
    store = ProfileStore(tmp_path)
    target = tmp_path / "unrelated"
    target.write_text("preserve")
    store.path_for(config).symlink_to(target)
    with pytest.raises(OSError):
        store.install(config)
    assert target.read_text() == "preserve"


def test_publish_without_hard_links(tmp_path, monkeypatch):
    monkeypatch.delattr(os, "link", raising=False)
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.write_text("new")
    destination.write_text("existing")
    with pytest.raises(FileExistsError):
        _publish_no_replace(source, destination)
    assert destination.read_text() == "existing"
    assert source.read_text() == "new"
    destination.unlink()
    _publish_no_replace(source, destination)
    assert destination.read_text() == "new"
