"""Tests for managed NetworkManager tunnel operations."""

from pathlib import Path
from unittest.mock import Mock, call

import pytest

from networkforge.nm_backend import NetworkManagerBackend
from networkforge.profile_lifecycle import LifecycleError, ProfileLifecycle
from networkforge.profile_store import ProfileStore
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_nm_runtime import ManagedTunnelRuntime

CONFIG = VpnProfileConfig("client", "wg0", VpnProtocol.WIREGUARD, VpnRole.CLIENT, Path("/vpn.conf"))
IDENTIFIER = "managed"


def runtime() -> tuple[ManagedTunnelRuntime, Mock]:
    lifecycle = Mock(spec=[*dir(ProfileLifecycle), "_run", "store"])
    lifecycle.store = Mock(spec=ProfileStore)
    lifecycle.store.path_for.return_value = Path("/managed.nmconnection")
    lifecycle._verify_owned.return_value = IDENTIFIER
    lifecycle._active_devices.return_value = {}
    lifecycle._uuids.return_value = set()
    lifecycle.deactivate.side_effect = NetworkManagerBackend.deactivate.__get__(lifecycle)
    values = {
        "connection.uuid": IDENTIFIER,
        "connection.type": "wireguard",
        "connection.interface-name": "wg0",
        "connection.autoconnect": "no",
        "wireguard.peer-routes": "no",
        "ipv4.never-default": "yes",
        "ipv6.never-default": "yes",
        "ipv4.gateway": "",
        "ipv6.gateway": "",
        "ipv4.routes": "",
        "ipv6.routes": "",
        "ipv4.routing-rules": "",
        "ipv6.routing-rules": "",
    }
    lifecycle._run.side_effect = lambda args: values[args[3]] if args[0] == "--escape" else ""
    return ManagedTunnelRuntime(lifecycle, CONFIG), lifecycle


def test_start_owned_connection() -> None:
    tunnel, lifecycle = runtime()
    tunnel.start()
    assert [item for item in lifecycle._run.call_args_list if item.args[0][0] == "connection"] == [
        call(["connection", "load", "/managed.nmconnection"]),
        call(["connection", "up", "uuid", IDENTIFIER]),
    ]
    lifecycle._verify_runtime.assert_called_once_with(CONFIG, IDENTIFIER)


def test_start_already_active() -> None:
    tunnel, lifecycle = runtime()
    lifecycle._active_devices.return_value = {IDENTIFIER: {"wg0"}}
    with pytest.raises(LifecycleError, match="Recover active VPN"):
        tunnel.start()
    lifecycle._run.assert_not_called()


def test_foreign_interface_rejected() -> None:
    tunnel, lifecycle = runtime()
    lifecycle._active_devices.return_value = {"foreign": {"wg0"}}
    with pytest.raises(LifecycleError, match="occupied"):
        tunnel.start()
    lifecycle._run.assert_not_called()


def test_unowned_connection_rejected() -> None:
    tunnel, lifecycle = runtime()
    lifecycle._verify_owned.side_effect = LifecycleError("unowned")
    with pytest.raises(LifecycleError, match="unowned"):
        tunnel.start()
    lifecycle._run.assert_not_called()


def test_stop_confirms_inactive() -> None:
    tunnel, lifecycle = runtime()
    lifecycle._uuids.side_effect = [{IDENTIFIER}, set()]
    tunnel.stop()
    lifecycle._run.assert_called_once_with(["connection", "down", "uuid", IDENTIFIER])


def test_stop_rejects_remaining_connection() -> None:
    tunnel, lifecycle = runtime()
    lifecycle._uuids.return_value = {IDENTIFIER}
    with pytest.raises(LifecycleError, match="remains active"):
        tunnel.stop()


@pytest.mark.parametrize("active", [True, False])
def test_inspect_state(active: bool) -> None:
    tunnel, lifecycle = runtime()
    lifecycle._uuids.return_value = {IDENTIFIER} if active else set()
    assert tunnel.is_active() is active
    assert all(item.args[0][0] == "--escape" for item in lifecycle._run.call_args_list)
