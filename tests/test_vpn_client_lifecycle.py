"""Tests for protected client lifecycle orchestration."""

from contextlib import nullcontext
from ipaddress import IPv4Network
from unittest.mock import Mock
from uuid import UUID

import pytest

from networkforge.nft_forward_guard import OwnedForwardGuard
from networkforge.vpn_client_lifecycle import ClientLifecycle
from networkforge.vpn_client_plan import ClientPlan
from networkforge.vpn_firewall import VpnForwardPolicy
from networkforge.vpn_policy_routes import plan_policy_routes
from networkforge.vpn_route_executor import RouteExecutor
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
