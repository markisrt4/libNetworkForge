"""Tests for fail-closed hotspot shutdown."""

from unittest.mock import MagicMock

import pytest

from networkforge.vpn_dhcp_runtime import DhcpRuntime
from networkforge.vpn_provisioning import VpnProvisioningError


def test_stop_before_health_check() -> None:
    store = MagicMock()
    callbacks = MagicMock()
    callbacks.is_active.return_value = False
    runtime = DhcpRuntime(
        store, callbacks.is_active, callbacks.start_hotspot, callbacks.stop_hotspot
    )
    runtime.stop()
    assert [call[0] for call in callbacks.mock_calls] == ["stop_hotspot", "is_active"]


def test_stop_rejects_remaining_hotspot() -> None:
    callbacks = MagicMock()
    callbacks.is_active.return_value = True
    runtime = DhcpRuntime(
        MagicMock(), callbacks.is_active, callbacks.start_hotspot, callbacks.stop_hotspot
    )
    with pytest.raises(VpnProvisioningError, match="remains active"):
        runtime.stop()
    callbacks.stop_hotspot.assert_called_once_with()
