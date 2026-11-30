"""Tests for VPN kernel routing execution primitives."""

import json

import pytest

from networkforge.vpn_policy_routes import PolicyRouteCommands
from networkforge.vpn_route_executor import RouteExecutionError, RouteExecutor


@pytest.mark.parametrize("entry", [{"priority": 2000}, {"priority": 2001}, {"table": 1000}])
def test_rule_collision(entry: dict[str, int]) -> None:
    executor = RouteExecutor(lambda command: json.dumps([entry]) if "rule" in command else "[]")
    with pytest.raises(RouteExecutionError):
        executor.require_unused(1000, 2000)


def test_route_collision() -> None:
    executor = RouteExecutor(lambda command: '[{"table":1000}]' if "route" in command else "[]")
    with pytest.raises(RouteExecutionError):
        executor.require_unused(1000, 2000)


@pytest.mark.parametrize("inventory", ["invalid", "{}", "[null]"])
def test_invalid_inventory(inventory: str) -> None:
    with pytest.raises(RouteExecutionError):
        RouteExecutor(lambda command: inventory).require_unused(1000, 2000)


def test_unused_identifiers() -> None:
    RouteExecutor(lambda command: "[]").require_unused(1000, 2000)


def test_activation_failure_preserves_rejection() -> None:
    calls: list[tuple[str, ...]] = []
    plan = PolicyRouteCommands(
        (("reject",),), (("route",), ("lookup",)), (("remove",),)
    )

    def runner(command: tuple[str, ...]) -> str:
        calls.append(command)
        if command == ("lookup",):
            raise RouteExecutionError("failure")
        return ""

    executor = RouteExecutor(runner)
    executor.prepare(plan)
    with pytest.raises(RouteExecutionError):
        executor.activate(plan)
    assert calls == [("reject",), ("route",), ("lookup",)]


def test_deactivation_retains_rejection() -> None:
    calls: list[tuple[str, ...]] = []

    def runner(command: tuple[str, ...]) -> str:
        calls.append(command)
        return ""

    plan = PolicyRouteCommands((("reject",),), (("route",),), (("remove",),))
    RouteExecutor(runner).deactivate(plan)
    assert calls == [("remove",)]
