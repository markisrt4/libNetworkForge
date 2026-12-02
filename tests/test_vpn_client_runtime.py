"""! @brief Verify protected client status against managed hotspot state."""

from contextlib import nullcontext
from unittest.mock import Mock
from uuid import uuid4

import pytest

from networkforge.profile_lifecycle import LifecycleError
from networkforge.vpn_client_runtime import ClientRuntime
from networkforge.vpn_if import VpnState, VpnStatus


@pytest.mark.parametrize("active", [False, True])
@pytest.mark.parametrize("hotspot_active", [False, True])
def test_status_requires_consistent_hotspot(active: bool, hotspot_active: bool) -> None:
    coordinator, tunnel, plan = Mock(), Mock(), Mock()
    coordinator.lock.side_effect = nullcontext
    tunnel.is_active.return_value = active
    coordinator.dhcp.is_active.return_value = hotspot_active
    runtime = ClientRuntime(coordinator, tunnel, uuid4())
    state = VpnState.ACTIVE if active else VpnState.INACTIVE
    assert runtime.status(plan) == VpnStatus(state, traffic_protected=active == hotspot_active)


def test_hotspot_inspection_failure_is_unverified() -> None:
    coordinator, tunnel, plan = Mock(), Mock(), Mock()
    coordinator.lock.side_effect = nullcontext
    tunnel.is_active.return_value = True
    coordinator.dhcp.is_active.side_effect = LifecycleError("inspection failed")
    runtime = ClientRuntime(coordinator, tunnel, uuid4())
    assert runtime.status(plan) == VpnStatus(VpnState.ACTIVE)
