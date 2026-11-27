"""Test lifecycle orchestration without NetworkManager."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from networkforge.profile_lifecycle import LifecycleError, ProfileLifecycle
from networkforge.provisioning import profile_uuid
from networkforge.router_config import RouterConfig

CONFIG = Path(__file__).resolve().parents[1] / "config" / "renegade.toml"


def test_install_loads_without_activation():
    config = RouterConfig.load(CONFIG)
    store = Mock()
    path = Path("/example/profile.nmconnection")
    store.install.return_value = path
    runner = Mock(side_effect=["", "", "", profile_uuid(config)])
    assert ProfileLifecycle(store, runner).install(config) == path
    runner.assert_any_call(["connection", "load", str(path)])
    assert runner.call_count == 4


def test_active_profile_cannot_be_removed():
    config = RouterConfig.load(CONFIG)
    store = Mock()
    runner = Mock(return_value=profile_uuid(config))
    with pytest.raises(LifecycleError, match="Stop"):
        ProfileLifecycle(store, runner).remove(config)
    store.remove.assert_not_called()


def test_remove_reloads_profiles():
    config = RouterConfig.load(CONFIG)
    store = Mock()
    store.remove.return_value = True
    runner = Mock(return_value="")
    assert ProfileLifecycle(store, runner).remove(config)
    runner.assert_any_call(["connection", "reload"])


def test_install_rejects_loaded_uuid():
    config = RouterConfig.load(CONFIG)
    store = Mock()
    runner = Mock(side_effect=["", profile_uuid(config)])
    with pytest.raises(LifecycleError, match="already loaded"):
        ProfileLifecycle(store, runner).install(config)
    store.install.assert_not_called()
