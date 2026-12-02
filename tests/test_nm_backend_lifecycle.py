"""Exercise shared NetworkManager lifecycle failure handling."""

from pathlib import Path
from unittest.mock import Mock, call

import pytest

from networkforge.nm_backend import (
    LifecycleError,
    NetworkManagerBackend,
    require_active_interface,
    require_free_interface,
    require_owned_profile,
)


@pytest.mark.parametrize("existed", [True, False])
def test_load_failure(existed: bool) -> None:
    runner = Mock(return_value="")
    remove = Mock(return_value=True)
    with pytest.raises(LifecycleError, match="not loaded"):
        NetworkManagerBackend(runner).load_profile(
            "owned", Path("/profile"), existed=existed, remove=remove
        )
    assert remove.call_count == int(not existed)


def test_load_uncertain_state_preserves_file() -> None:
    runner = Mock(side_effect=[LifecycleError("load failed"), OSError("unknown state")])
    remove = Mock()
    with pytest.raises(OSError):
        NetworkManagerBackend(runner).load_profile(
            "owned", Path("/profile"), existed=False, remove=remove
        )
    remove.assert_not_called()


@pytest.mark.parametrize("remaining", ["", "owned"])
def test_activation_rollback(remaining: str) -> None:
    runner = Mock(side_effect=["", "owned", "", remaining])
    verify = Mock(side_effect=LifecycleError("verification failed"))
    expected = "rollback did not complete" if remaining else "verification failed"
    with pytest.raises(LifecycleError, match=expected):
        NetworkManagerBackend(runner).activate_verified("owned", "eth0", verify)
    assert runner.call_args_list[0] == call(["connection", "up", "uuid", "owned", "ifname", "eth0"])
    assert runner.call_args_list[2] == call(["connection", "down", "uuid", "owned"])


def test_reload_rejects_remaining_uuid() -> None:
    with pytest.raises(LifecycleError, match="remains loaded"):
        NetworkManagerBackend(Mock(return_value="owned")).reload_removed_profile("owned")


def test_ownership_requires_unique_filename() -> None:
    path = Path("/profile")
    reader = Mock(return_value="owned content")
    require_owned_profile([str(path)], path, reader)
    with pytest.raises(LifecycleError, match="not a managed profile"):
        require_owned_profile([str(path), str(path)], path, reader)
    reader.assert_called_once_with(path)


def test_interface_checks() -> None:
    active = {"owned": {"eth0"}, "foreign": {"eth1"}}
    require_free_interface(active, "owned", "eth0", error="occupied")
    require_active_interface(active, "owned", "eth0", error="wrong interface")
    with pytest.raises(LifecycleError, match="occupied"):
        require_free_interface(active, "owned", "eth1", error="occupied")
    with pytest.raises(LifecycleError, match="wrong interface"):
        require_active_interface(active, "owned", "eth1", error="wrong interface")


def test_virtual_activation_omits_device_selector() -> None:
    runner = Mock(return_value="")
    verify = Mock()
    NetworkManagerBackend(runner).activate_verified("owned", None, verify)
    runner.assert_called_once_with(["connection", "up", "uuid", "owned"])
    verify.assert_called_once_with()
