"""Test lifecycle orchestration without NetworkManager."""

from contextlib import nullcontext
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
    store.lifecycle_lock.return_value = nullcontext()
    path = Path("/example/profile.nmconnection")
    store.install.return_value = path
    store.path_for.return_value = path
    runner = Mock(side_effect=["", "", "", profile_uuid(config)])
    assert ProfileLifecycle(store, runner).install(config) == path
    runner.assert_any_call(["connection", "load", str(path)])
    assert runner.call_count == 4


def test_active_profile_cannot_be_removed():
    config = RouterConfig.load(CONFIG)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    runner = Mock(return_value=profile_uuid(config))
    with pytest.raises(LifecycleError, match="Stop"):
        ProfileLifecycle(store, runner).remove(config)
    store.remove.assert_not_called()


def test_remove_reloads_profiles():
    config = RouterConfig.load(CONFIG)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    store.remove.return_value = True
    runner = Mock(return_value="")
    assert ProfileLifecycle(store, runner).remove(config)
    runner.assert_any_call(["connection", "reload"])


def test_install_rejects_loaded_uuid():
    config = RouterConfig.load(CONFIG)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    store.path_for.return_value = Path("/example/profile.nmconnection")
    runner = Mock(side_effect=["", profile_uuid(config), "/other/profile"])
    with pytest.raises(LifecycleError, match="already loaded"):
        ProfileLifecycle(store, runner).install(config)
    store.install.assert_not_called()


def test_loaded_managed_profile_is_idempotent(tmp_path):
    config = RouterConfig.load(CONFIG)
    path = tmp_path / "profile.nmconnection"
    path.touch()
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    store.path_for.return_value = path
    store.install.return_value = path
    runner = Mock(side_effect=["", profile_uuid(config), str(path)])
    assert ProfileLifecycle(store, runner).install(config) == path
    assert runner.call_count == 3


@pytest.mark.parametrize("existed", [False, True])
def test_failed_load_preserves_existing_file(tmp_path, existed):
    config = RouterConfig.load(CONFIG)
    path = tmp_path / "profile.nmconnection"
    if existed:
        path.touch()
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    store.path_for.return_value = path
    store.install.return_value = path
    runner = Mock(side_effect=["", "", LifecycleError("load failed"), ""])
    with pytest.raises(LifecycleError, match="load failed"):
        ProfileLifecycle(store, runner).install(config)
    assert store.remove.call_count == int(not existed)


def test_start_verifies_active_uuid():
    config = RouterConfig.load(CONFIG)
    identifier = profile_uuid(config)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    path = Path("/example/profile.nmconnection")
    store.path_for.return_value = path
    runner = Mock(side_effect=[str(path), "", "", identifier])
    ProfileLifecycle(store, runner).start(config)
    runner.assert_any_call(["connection", "up", "uuid", identifier])


def test_start_failure_deactivates_partial_connection():
    config = RouterConfig.load(CONFIG)
    identifier = profile_uuid(config)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    path = Path("/example/profile.nmconnection")
    store.path_for.return_value = path
    runner = Mock(
        side_effect=[str(path), "", LifecycleError("up failed"), identifier, ""]
    )
    with pytest.raises(LifecycleError, match="up failed"):
        ProfileLifecycle(store, runner).start(config)
    runner.assert_any_call(["connection", "down", "uuid", identifier])


def test_stop_verifies_inactive_uuid():
    config = RouterConfig.load(CONFIG)
    identifier = profile_uuid(config)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    path = Path("/example/profile.nmconnection")
    store.path_for.return_value = path
    runner = Mock(side_effect=[str(path), identifier, "", ""])
    ProfileLifecycle(store, runner).stop(config)
    runner.assert_any_call(["connection", "down", "uuid", identifier])


def test_start_rejects_unmanaged_connection():
    config = RouterConfig.load(CONFIG)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    store.path_for.return_value = Path("/example/profile.nmconnection")
    runner = Mock(return_value="/other/profile")
    with pytest.raises(LifecycleError, match="not a managed"):
        ProfileLifecycle(store, runner).start(config)
    assert runner.call_count == 1
