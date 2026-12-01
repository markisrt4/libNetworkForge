"""! @brief Exercise managed hotspot operations without NetworkManager."""

from typing import cast
from unittest.mock import MagicMock

import pytest

from networkforge.nm_backend import NetworkManagerBackend
from networkforge.profile_lifecycle import LifecycleError
from networkforge.vpn_hotspot_runtime import ManagedHotspotRuntime


@pytest.fixture
def runtime() -> ManagedHotspotRuntime:
    """! @brief Construct a managed hotspot with isolated dependencies."""
    lifecycle = MagicMock()
    config = MagicMock()
    config.lan_wifi.interface = "wlan0"
    lifecycle._verify_owned.return_value = "owned"
    lifecycle._active_devices.return_value = {}
    lifecycle._uuids.return_value = set()
    lifecycle.deactivate.side_effect = NetworkManagerBackend.deactivate.__get__(lifecycle)
    return ManagedHotspotRuntime(lifecycle, config)


def test_inactive(runtime: ManagedHotspotRuntime) -> None:
    assert not runtime.is_active()


def test_start(runtime: ManagedHotspotRuntime) -> None:
    runtime.start()
    cast(MagicMock, runtime.lifecycle)._run.assert_called_once_with(
        ["connection", "up", "uuid", "owned", "ifname", "wlan0"]
    )
    cast(MagicMock, runtime.lifecycle)._verify_runtime.assert_called_once_with(
        runtime.config, "owned"
    )


def test_foreign_interface(runtime: ManagedHotspotRuntime) -> None:
    cast(MagicMock, runtime.lifecycle)._active_devices.return_value = {"foreign": {"wlan0"}}
    with pytest.raises(LifecycleError, match="occupied"):
        runtime.start()
    cast(MagicMock, runtime.lifecycle)._run.assert_not_called()


def test_stop(runtime: ManagedHotspotRuntime) -> None:
    cast(MagicMock, runtime.lifecycle)._uuids.side_effect = [{"owned"}, set()]
    runtime.stop()
    cast(MagicMock, runtime.lifecycle)._run.assert_called_once_with(
        ["connection", "down", "uuid", "owned"]
    )


def test_stop_failure(runtime: ManagedHotspotRuntime) -> None:
    cast(MagicMock, runtime.lifecycle)._uuids.return_value = {"owned"}
    with pytest.raises(LifecycleError, match="remains active"):
        runtime.stop()


def test_unowned(runtime: ManagedHotspotRuntime) -> None:
    cast(MagicMock, runtime.lifecycle)._verify_owned.side_effect = LifecycleError("unowned")
    with pytest.raises(LifecycleError, match="unowned"):
        runtime.start()
    cast(MagicMock, runtime.lifecycle)._run.assert_not_called()
