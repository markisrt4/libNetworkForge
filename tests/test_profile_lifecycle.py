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
    runner = Mock(side_effect=["", profile_uuid(config), f"{profile_uuid(config)}:/other/profile"])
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
    runner = Mock(side_effect=["", profile_uuid(config), f"{profile_uuid(config)}:{path}"])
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
    runner = Mock(
        side_effect=[
            f"{identifier}:{path}",
            "",
            "",
            f"{identifier}:{config.lan_wifi.interface}",
            str(config.lan_wifi.address),
        ]
    )
    ProfileLifecycle(store, runner).start(config)
    runner.assert_any_call(
        ["connection", "up", "uuid", identifier, "ifname", config.lan_wifi.interface]
    )


def test_start_failure_deactivates_partial_connection():
    config = RouterConfig.load(CONFIG)
    identifier = profile_uuid(config)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    path = Path("/example/profile.nmconnection")
    store.path_for.return_value = path
    runner = Mock(
        side_effect=[f"{identifier}:{path}", "", LifecycleError("up failed"), identifier, "", ""]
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
    runner = Mock(side_effect=[f"{identifier}:{path}", identifier, "", ""])
    ProfileLifecycle(store, runner).stop(config)
    runner.assert_any_call(["connection", "down", "uuid", identifier])


def test_start_rejects_unmanaged_connection():
    config = RouterConfig.load(CONFIG)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    store.path_for.return_value = Path("/example/profile.nmconnection")
    runner = Mock(return_value=f"{profile_uuid(config)}:/other/profile")
    with pytest.raises(LifecycleError, match="not a managed"):
        ProfileLifecycle(store, runner).start(config)
    assert runner.call_count == 1


def test_start_rejects_occupied_interface():
    config = RouterConfig.load(CONFIG)
    identifier = profile_uuid(config)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    path = Path("/example/profile.nmconnection")
    store.path_for.return_value = path
    runner = Mock(side_effect=[f"{identifier}:{path}", f"other:{config.lan_wifi.interface}"])
    with pytest.raises(LifecycleError, match="occupied"):
        ProfileLifecycle(store, runner).start(config)
    assert runner.call_count == 2


@pytest.mark.parametrize("wrong_interface", [False, True])
def test_start_rolls_back_invalid_runtime(wrong_interface):
    config = RouterConfig.load(CONFIG)
    identifier = profile_uuid(config)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    path = Path("/example/profile.nmconnection")
    store.path_for.return_value = path
    interface = "wrong0" if wrong_interface else config.lan_wifi.interface
    responses = [f"{identifier}:{path}", "", "", f"{identifier}:{interface}"]
    if not wrong_interface:
        responses.append("192.0.2.1/24")
    runner = Mock(side_effect=[*responses, identifier, "", ""])
    with pytest.raises(LifecycleError, match="LAN"):
        ProfileLifecycle(store, runner).start(config)
    runner.assert_any_call(["connection", "down", "uuid", identifier])


def test_existing_active_profile_is_not_rolled_back():
    config = RouterConfig.load(CONFIG)
    identifier = profile_uuid(config)
    store = Mock()
    store.lifecycle_lock.return_value = nullcontext()
    path = Path("/example/profile.nmconnection")
    store.path_for.return_value = path
    active = f"{identifier}:{config.lan_wifi.interface}"
    runner = Mock(side_effect=[f"{identifier}:{path}", active, active, "192.0.2.1/24"])
    with pytest.raises(LifecycleError, match="IPv4"):
        ProfileLifecycle(store, runner).start(config)
    assert runner.call_count == 4


def test_filename_inventory_matches_exact_uuid():
    runner = Mock(return_value="other:/other/file\nmanaged:/run/profile:one\n")
    lifecycle = ProfileLifecycle(Mock(), runner)
    assert lifecycle._filenames("managed") == ["/run/profile:one"]
    runner.assert_called_once_with(
        ["-t", "--escape", "no", "-f", "UUID,FILENAME", "connection", "show"]
    )


def test_filename_inventory_preserves_duplicates():
    runner = Mock(return_value="managed:/one\nmanaged:/two\n")
    assert ProfileLifecycle(Mock(), runner)._filenames("managed") == ["/one", "/two"]
