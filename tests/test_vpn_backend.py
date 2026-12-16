"""Tests for the public protected client backend."""

from contextlib import nullcontext
from unittest.mock import Mock, patch

import pytest

from networkforge.profile_lifecycle import LifecycleError
from networkforge.vpn_backend import ProtectedClientBackend
from networkforge.vpn_if import VpnState, VpnStatus


@pytest.fixture
def bound() -> tuple[ProtectedClientBackend, Mock, Mock, Mock, Mock]:
    lifecycle, runtime, plan, config = Mock(), Mock(), Mock(), Mock()
    runtime.tunnel.config = config
    return ProtectedClientBackend(lifecycle, runtime, plan), lifecycle, runtime, plan, config


@pytest.mark.parametrize("operation", ["install", "start", "stop", "remove", "get_status"])
def test_reject_unbound_config(
    bound: tuple[ProtectedClientBackend, Mock, Mock, Mock, Mock], operation: str
) -> None:
    backend, lifecycle, runtime, _, _ = bound
    with (
        patch("networkforge.vpn_backend.service_lock") as lock,
        pytest.raises(LifecycleError),
    ):
        getattr(backend, operation)(Mock())
    lock.assert_not_called()
    assert not lifecycle.mock_calls
    assert not runtime.mock_calls


def test_public_operations(bound: tuple[ProtectedClientBackend, Mock, Mock, Mock, Mock]) -> None:
    backend, lifecycle, runtime, plan, config = bound
    runtime.status.return_value = VpnStatus(VpnState.INACTIVE, traffic_protected=True)
    with (
        patch("networkforge.vpn_backend.service_lock", side_effect=nullcontext) as lock,
        patch("networkforge.vpn_backend.initialize") as initialize,
    ):
        backend.install(config)
        backend.start(config)
        backend.stop(config)
        assert backend.get_status(config) == runtime.status.return_value
        backend.remove(config)
    assert lock.call_count == 4
    lifecycle.install.assert_called_once_with(config)
    initialize.assert_called_once_with(runtime, plan)
    assert runtime.coordinator.recover.call_count == 2
    runtime.coordinator.recover.assert_called_with(plan, runtime.owner)
    lifecycle.remove.assert_called_once_with(config)


@pytest.mark.parametrize(
    "status",
    [
        VpnStatus(VpnState.ACTIVE, traffic_protected=True),
        VpnStatus(VpnState.UNKNOWN),
        VpnStatus(VpnState.INACTIVE),
    ],
)
def test_remove_rejects_unverified_state(
    bound: tuple[ProtectedClientBackend, Mock, Mock, Mock, Mock], status: VpnStatus
) -> None:
    backend, lifecycle, runtime, _, config = bound
    runtime.status.return_value = status
    with (
        patch("networkforge.vpn_backend.service_lock", side_effect=nullcontext),
        pytest.raises(LifecycleError),
    ):
        backend.remove(config)
    lifecycle.remove.assert_not_called()
    runtime.coordinator.recover.assert_not_called()


def test_failed_recovery_prevents_removal(
    bound: tuple[ProtectedClientBackend, Mock, Mock, Mock, Mock],
) -> None:
    backend, lifecycle, runtime, _, config = bound
    runtime.status.return_value = VpnStatus(VpnState.INACTIVE, traffic_protected=True)
    runtime.coordinator.recover.side_effect = LifecycleError("Recovery failed")
    with (
        patch("networkforge.vpn_backend.service_lock", side_effect=nullcontext),
        pytest.raises(LifecycleError),
    ):
        backend.remove(config)
    lifecycle.remove.assert_not_called()
