"""Tests for protected client lifecycle orchestration."""

from contextlib import nullcontext
from ipaddress import IPv4Network
from unittest.mock import Mock
from uuid import UUID

import pytest

from networkforge.nft_forward_guard import FirewallError, OwnedForwardGuard
from networkforge.profile_lifecycle import LifecycleError
from networkforge.vpn_client_lifecycle import ClientLifecycle
from networkforge.vpn_client_plan import ClientPlan
from networkforge.vpn_client_runtime import ClientRuntime
from networkforge.vpn_firewall import VpnForwardPolicy
from networkforge.vpn_if import VpnState, VpnStatus
from networkforge.vpn_policy_routes import plan_policy_routes
from networkforge.vpn_route_executor import RouteExecutionError, RouteExecutor
from networkforge.vpn_routes import VpnRoutePlan

OWNER = UUID(int=1)
POLICY = VpnForwardPolicy("wlan0", "wg0", protect_dns=True)
ROUTES = VpnRoutePlan("wg0", (IPv4Network("0.0.0.0/0"),))
PLAN = ClientPlan(POLICY, ROUTES, plan_policy_routes(POLICY, ROUTES, 1000, 2000), 1000, 2000)


def setup() -> tuple[ClientLifecycle, Mock]:
    events = Mock()
    events.firewall = Mock(spec=OwnedForwardGuard)
    events.routing = Mock(spec=RouteExecutor)
    lifecycle = ClientLifecycle(
        events.firewall,
        events.routing,
        nullcontext,
        events.start,
        events.stop,
        events.verify,
    )
    return lifecycle, events


def test_start_order() -> None:
    lifecycle, events = setup()
    lifecycle.start(PLAN, OWNER)
    assert [call[0] for call in events.mock_calls] == [
        "routing.require_unused",
        "firewall.install",
        "routing.prepare",
        "routing.verify",
        "start",
        "verify",
        "firewall.verify",
        "routing.activate_verified",
    ]


@pytest.mark.parametrize("stage", ["start", "verify", "activate_verified"])
def test_start_failure_stops_tunnel(stage: str) -> None:
    lifecycle, events = setup()
    target = events.routing if stage == "activate_verified" else events
    getattr(target, stage).side_effect = RuntimeError("injected")
    with pytest.raises(RuntimeError, match="injected"):
        lifecycle.start(PLAN, OWNER)
    events.stop.assert_called_once_with()


def test_firewall_failure_prevents_start() -> None:
    lifecycle, events = setup()
    events.firewall.install.side_effect = RuntimeError("injected")
    with pytest.raises(RuntimeError, match="injected"):
        lifecycle.start(PLAN, OWNER)
    events.start.assert_not_called()
    events.routing.prepare.assert_not_called()


def test_stop_order() -> None:
    lifecycle, events = setup()
    lifecycle.stop(PLAN, OWNER)
    assert [call[0] for call in events.mock_calls] == [
        "firewall.verify",
        "routing.verify",
        "routing.deactivate",
        "stop",
        "routing.verify",
        "firewall.verify",
    ]


def test_stop_even_when_route_removal_fails() -> None:
    lifecycle, events = setup()
    events.routing.deactivate.side_effect = RuntimeError("injected")
    with pytest.raises(RuntimeError, match="injected"):
        lifecycle.stop(PLAN, OWNER)
    events.stop.assert_called_once_with()


def test_resume_reuses_protection() -> None:
    lifecycle, events = setup()
    lifecycle.resume(PLAN, OWNER)
    events.firewall.install.assert_not_called()
    events.routing.prepare.assert_not_called()
    events.routing.require_unused.assert_not_called()
    events.routing.activate_verified.assert_called_once()


@pytest.mark.parametrize("component", ["firewall", "routing"])
def test_resume_rejects_unverified_protection(component: str) -> None:
    lifecycle, events = setup()
    getattr(events, component).verify.side_effect = RuntimeError("injected")
    with pytest.raises(RuntimeError, match="injected"):
        lifecycle.resume(PLAN, OWNER)
    events.start.assert_not_called()


@pytest.mark.parametrize("active", [True, False])
@pytest.mark.parametrize("protected", [True, False])
def test_status(active: bool, protected: bool) -> None:
    lifecycle, events = setup()
    tunnel = Mock()
    tunnel.is_active.return_value = active
    if not protected:
        events.firewall.verify.side_effect = FirewallError("injected")
    runtime = ClientRuntime(lifecycle, tunnel, OWNER)
    state = VpnState.ACTIVE if active else VpnState.INACTIVE
    assert runtime.status(PLAN) == VpnStatus(state, protected)
    events.start.assert_not_called()
    events.stop.assert_not_called()


def test_status_unknown() -> None:
    lifecycle, _ = setup()
    tunnel = Mock()
    tunnel.is_active.side_effect = LifecycleError("injected")
    assert ClientRuntime(lifecycle, tunnel, OWNER).status(PLAN) == VpnStatus(VpnState.UNKNOWN)


def test_recover_inactive_routes() -> None:
    lifecycle, events = setup()
    lifecycle.recover(PLAN, OWNER)
    events.routing.deactivate.assert_not_called()
    events.stop.assert_called_once_with()
    assert events.routing.verify.call_count == 1
    events.routing.reconcile.assert_called_once()
    assert events.firewall.verify.call_count == 2


def test_recover_active_routes() -> None:
    lifecycle, events = setup()
    lifecycle.recover(PLAN, OWNER)
    events.routing.reconcile.assert_called_once()
    events.stop.assert_called_once_with()


def test_recover_unknown_routes_retains_rules() -> None:
    lifecycle, events = setup()
    events.routing.reconcile.side_effect = RouteExecutionError("unknown")
    with pytest.raises(RouteExecutionError, match="unknown"):
        lifecycle.recover(PLAN, OWNER)
    events.routing.deactivate.assert_not_called()
    events.stop.assert_called_once_with()


def test_recover_unknown_firewall_retains_rules() -> None:
    lifecycle, events = setup()
    events.firewall.verify.side_effect = FirewallError("unknown")
    with pytest.raises(FirewallError, match="unknown"):
        lifecycle.recover(PLAN, OWNER)
    events.routing.verify.assert_not_called()
    events.routing.deactivate.assert_not_called()
    events.stop.assert_called_once_with()


def test_recover_failed_deactivation_stops_tunnel() -> None:
    lifecycle, events = setup()
    events.routing.reconcile.side_effect = RouteExecutionError("delete failed")
    with pytest.raises(RouteExecutionError, match="delete failed"):
        lifecycle.recover(PLAN, OWNER)
    events.stop.assert_called_once_with()


def test_recover_failed_shutdown_is_not_success() -> None:
    lifecycle, events = setup()
    events.stop.side_effect = LifecycleError("still active")
    with pytest.raises(LifecycleError, match="still active"):
        lifecycle.recover(PLAN, OWNER)


@pytest.mark.parametrize("operation", ["start", "resume"])
def test_binding_failure_prevents_activation(operation: str) -> None:
    lifecycle, events = setup()
    lifecycle.verify_plan = Mock(side_effect=ValueError("configuration drift"))
    with pytest.raises(ValueError, match="configuration drift"):
        getattr(lifecycle, operation)(PLAN, OWNER)
    assert not events.mock_calls


def test_binding_drift_after_tunnel_start() -> None:
    lifecycle, events = setup()
    lifecycle.verify_plan = Mock(side_effect=[None, ValueError("configuration drift")])
    with pytest.raises(ValueError, match="configuration drift"):
        lifecycle.start(PLAN, OWNER)
    events.routing.activate_verified.assert_not_called()
    events.stop.assert_called_once_with()


def test_dhcp_activation_follows_verified_routing() -> None:
    lifecycle, events = setup()
    lifecycle.dhcp = events.dhcp
    lifecycle.start(PLAN, OWNER)
    names = [item[0] for item in events.mock_calls]
    assert names.index("firewall.install") < names.index("dhcp.prepare")
    assert names.index("dhcp.prepare") < names.index("start")
    assert names.index("routing.activate_verified") < names.index("dhcp.activate")


def test_dhcp_activation_failure_rolls_back_routes() -> None:
    lifecycle, events = setup()
    lifecycle.dhcp = events.dhcp
    events.dhcp.activate.side_effect = RuntimeError("hotspot failed")
    with pytest.raises(RuntimeError, match="hotspot failed"):
        lifecycle.start(PLAN, OWNER)
    events.dhcp.stop.assert_called_once_with()
    events.routing.deactivate.assert_called_once_with(PLAN.commands)
    events.stop.assert_called_once_with()


def test_dhcp_rollback_failure_still_stops_tunnel() -> None:
    lifecycle, events = setup()
    lifecycle.dhcp = events.dhcp
    events.dhcp.activate.side_effect = RuntimeError("hotspot failed")
    events.routing.deactivate.side_effect = RouteExecutionError("rollback failed")
    with pytest.raises(RouteExecutionError, match="rollback failed"):
        lifecycle.start(PLAN, OWNER)
    events.stop.assert_called_once_with()


@pytest.mark.parametrize("operation", ["stop", "recover"])
def test_hotspot_stops_before_routing_changes(operation: str) -> None:
    lifecycle, events = setup()
    lifecycle.dhcp = events.dhcp
    getattr(lifecycle, operation)(PLAN, OWNER)
    names = [item[0] for item in events.mock_calls]
    mutation = "routing.deactivate" if operation == "stop" else "routing.reconcile"
    assert names.index("dhcp.stop") < names.index(mutation) < names.index("stop")


@pytest.mark.parametrize("operation", ["stop", "recover"])
@pytest.mark.parametrize("component", ["dhcp", "firewall", "routing"])
def test_shutdown_failure_still_stops_tunnel(operation: str, component: str) -> None:
    lifecycle, events = setup()
    lifecycle.dhcp = events.dhcp
    if component == "dhcp":
        events.dhcp.stop.side_effect = RuntimeError("injected")
    elif component == "firewall":
        events.firewall.verify.side_effect = FirewallError("injected")
    elif operation == "stop":
        events.routing.verify.side_effect = RouteExecutionError("injected")
    else:
        events.routing.reconcile.side_effect = RouteExecutionError("injected")
    with pytest.raises(RuntimeError, match="injected"):
        getattr(lifecycle, operation)(PLAN, OWNER)
    events.dhcp.stop.assert_called_once_with()
    events.stop.assert_called_once_with()
    events.routing.deactivate.assert_not_called()
    if component != "routing" or operation == "stop":
        events.routing.reconcile.assert_not_called()
