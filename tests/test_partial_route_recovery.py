"""Exercise interrupted policy routing preparation without host changes."""

import json
from ipaddress import ip_network
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from networkforge.routing.plan import plan_isolated_routes
from networkforge.routing_executor import RouteExecutionError, RouteExecutor


@pytest.mark.parametrize("missing", ["-4", "-6", "both"])
def test_restore_missing_terminal_rules(missing: str) -> None:
    policy = SimpleNamespace(lan_interface="lan0", tunnel_interface="wg0")
    routes = SimpleNamespace(destinations=(ip_network("0.0.0.0/0"), ip_network("::/0")))
    plan = plan_isolated_routes("lan0", "wg0", {4, 6}, 1000, 2000)
    terminal = {"priority": 2001, "src": "all", "iif": "lan0", "action": "7"}
    present = {family for family in ("-4", "-6") if missing not in (family, "both")}
    calls: list[tuple[str, ...]] = []

    def runner(command: tuple[str, ...]) -> str:
        family = command[1]
        if command in plan.prepare:
            calls.append(command)
            present.add(family)
            return ""
        if "rule" in command:
            return json.dumps([terminal] if family in present else [])
        return "[]"

    RouteExecutor(runner).reconcile(plan, policy, routes, 1000, 2000)
    assert calls == [command for command in plan.prepare if missing in (command[1], "both")]
    assert present == {"-4", "-6"}


@pytest.mark.parametrize(
    "foreign",
    [
        {"priority": 2001, "src": "all", "iif": "other0", "action": "7"},
        {"priority": 2000, "src": "all", "table": 1000},
        {"priority": 1999, "src": "all", "table": 1000},
    ],
)
def test_foreign_rule_prevents_all_mutations(foreign: dict[str, str | int]) -> None:
    policy = SimpleNamespace(lan_interface="lan0", tunnel_interface="wg0")
    routes = SimpleNamespace(destinations=(ip_network("0.0.0.0/0"), ip_network("::/0")))
    plan = plan_isolated_routes("lan0", "wg0", {4, 6}, 1000, 2000)
    runner = Mock(
        side_effect=lambda command: (
            json.dumps([foreign]) if command[1] == "-6" and "rule" in command else "[]"
        )
    )
    with pytest.raises(RouteExecutionError):
        RouteExecutor(runner).reconcile(plan, policy, routes, 1000, 2000)
    assert all("show" in entry.args[0] for entry in runner.call_args_list)
