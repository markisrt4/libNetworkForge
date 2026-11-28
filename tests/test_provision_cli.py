"""Verify CLI validation and privilege boundaries."""

from pathlib import Path
from unittest.mock import Mock

from networkforge import provision_cli

CONFIG = Path(__file__).resolve().parents[1] / "config" / "renegade.toml"


def test_validate_does_not_modify_profiles(monkeypatch):
    manager = Mock()
    lifecycle = Mock()
    monkeypatch.setattr(provision_cli, "RouterManager", manager)
    monkeypatch.setattr(provision_cli, "ProfileLifecycle", lifecycle)
    assert provision_cli.main(["validate", "--config", str(CONFIG)]) == 0
    manager.return_value.validate.assert_called_once()
    lifecycle.assert_not_called()


def test_install_requires_root(monkeypatch):
    monkeypatch.setattr(provision_cli, "RouterManager", Mock())
    monkeypatch.setattr(provision_cli.os, "geteuid", lambda: 1000)
    lifecycle = Mock()
    monkeypatch.setattr(provision_cli, "ProfileLifecycle", lifecycle)
    assert provision_cli.main(["install", "--config", str(CONFIG)]) == 1
    lifecycle.assert_not_called()


def test_install_delegates_to_lifecycle(monkeypatch):
    manager = Mock()
    lifecycle = Mock()
    monkeypatch.setattr(provision_cli, "RouterManager", manager)
    monkeypatch.setattr(provision_cli, "ProfileLifecycle", lifecycle)
    monkeypatch.setattr(provision_cli.os, "geteuid", lambda: 0)
    assert provision_cli.main(["install", "--config", str(CONFIG)]) == 0
    manager.return_value.validate.assert_called_once()
    lifecycle.return_value.install.assert_called_once()


def test_remove_does_not_require_attached_hardware(monkeypatch):
    manager = Mock()
    lifecycle = Mock()
    monkeypatch.setattr(provision_cli, "RouterManager", manager)
    monkeypatch.setattr(provision_cli, "ProfileLifecycle", lifecycle)
    monkeypatch.setattr(provision_cli.os, "geteuid", lambda: 0)
    assert provision_cli.main(["remove", "--config", str(CONFIG)]) == 0
    manager.assert_not_called()
    lifecycle.return_value.remove.assert_called_once()
