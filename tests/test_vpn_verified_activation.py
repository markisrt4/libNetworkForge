"""Tests for verified VPN routing activation and recovery."""

from ipaddress import IPv4Network
from unittest.mock import patch

import pytest

from networkforge.vpn_firewall import VpnForwardPolicy
from networkforge.vpn_policy_routes import plan_policy_routes
from networkforge.vpn_route_executor import RouteExecutionError, RouteExecutor
from networkforge.vpn_routes import VpnRoutePlan

POLICY = VpnForwardPolicy("wlan0", "wg0")
ROUTES = VpnRoutePlan("wg0", (IPv4Network("0.0.0.0/0"),))
PLAN = plan_policy_routes(POLICY, ROUTES, 1000, 2000)


def activate(executor: RouteExecutor) -> None:
    executor.activate_verified(PLAN, POLICY, ROUTES, 1000, 2000)


def test_verified_success() -> None:
    calls: list[tuple[str, ...]] = []

    def run(command: tuple[str, ...]) -> str:
        calls.append(command)
        return ""

    with patch.object(RouteExecutor, "verify") as verify:
        activate(RouteExecutor(run))
    assert calls == list(PLAN.activate)
    assert [call.kwargs["active"] for call in verify.call_args_list] == [False, True]


@pytest.mark.parametrize("rollback_fails", [False, True])
def test_partial_failure(rollback_fails: bool) -> None:
    calls: list[tuple[str, ...]] = []

    def run(command: tuple[str, ...]) -> str:
        calls.append(command)
        if command == PLAN.activate[1] or (rollback_fails and command[3] == "del"):
            raise RouteExecutionError("injected failure")
        return ""

    with patch.object(RouteExecutor, "verify") as verify, pytest.raises(RouteExecutionError):
        activate(RouteExecutor(run))
    assert calls == [*PLAN.activate, PLAN.deactivate[1]]
    assert [call.kwargs["active"] for call in verify.call_args_list] == (
        [False] if rollback_fails else [False, False]
    )


def test_failed_postcondition_reverses_all_additions() -> None:
    calls: list[tuple[str, ...]] = []

    def run(command: tuple[str, ...]) -> str:
        calls.append(command)
        return ""

    with (
        patch.object(
            RouteExecutor, "verify", side_effect=[None, RouteExecutionError("mismatch"), None]
        ),
        pytest.raises(RouteExecutionError, match="mismatch"),
    ):
        activate(RouteExecutor(run))
    assert calls == [*PLAN.activate, *PLAN.deactivate]


def test_failed_precondition_does_not_mutate_kernel() -> None:
    with (
        patch.object(RouteExecutor, "verify", side_effect=RouteExecutionError("unsafe")),
        pytest.raises(RouteExecutionError, match="unsafe"),
    ):
        activate(RouteExecutor(lambda _: pytest.fail("unexpected mutation")))
