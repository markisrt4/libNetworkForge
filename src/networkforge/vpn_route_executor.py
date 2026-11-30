"""! @brief Execute VPN policy routing operations without replacing existing routes."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

from .vpn_policy_routes import PolicyRouteCommands


class RouteExecutionError(RuntimeError):
    """! @brief Kernel routing operation failed or ownership is uncertain."""


def run_ip(command: tuple[str, ...]) -> str:
    """! @brief Execute an iproute2 operation with bounded runtime."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RouteExecutionError("Kernel routing operation failed") from exc
    return result.stdout


@dataclass(slots=True)
class RouteExecutor:
    """! @brief Execute prepared routing commands after external firewall verification."""

    runner: Callable[[tuple[str, ...]], str] = run_ip

    def require_unused(self, table: int, priority: int) -> None:
        """! @brief Reject existing routes and reserved priority collisions."""
        if not 1000 <= table <= 2147483647 or not 1000 <= priority <= 32764:
            raise ValueError("Invalid routing identifiers")
        for family in ("-4", "-6"):
            try:
                routes = json.loads(
                    self.runner(("ip", family, "-j", "route", "show", "table", "all"))
                )
                rules = json.loads(self.runner(("ip", family, "-j", "rule", "show")))
            except (ValueError, TypeError) as exc:
                raise RouteExecutionError("Invalid kernel routing inventory") from exc
            if not isinstance(routes, list) or not isinstance(rules, list):
                raise RouteExecutionError("Invalid kernel routing inventory")
            for route in routes:
                if not isinstance(route, dict):
                    raise RouteExecutionError("Invalid kernel route entry")
                if str(route.get("table")) == str(table):
                    raise RouteExecutionError("VPN routing table is occupied")
            for rule in rules:
                if not isinstance(rule, dict):
                    raise RouteExecutionError("Invalid kernel rule entry")
                if str(rule.get("priority")) in {str(priority), str(priority + 1)}:
                    raise RouteExecutionError("VPN rule priority is occupied")
                if str(rule.get("table")) == str(table):
                    raise RouteExecutionError("VPN routing table is referenced")

    def prepare(self, plan: PolicyRouteCommands) -> None:
        """! @brief Install terminal rejection rules before tunnel activation."""
        for command in plan.prepare:
            self.runner(command)

    def activate(self, plan: PolicyRouteCommands) -> None:
        """! @brief Install tunnel routes; preserve rejection rules on failure."""
        for command in plan.activate:
            self.runner(command)

    def deactivate(self, plan: PolicyRouteCommands) -> None:
        """! @brief Remove tunnel routing while retaining terminal rejection rules."""
        for command in plan.deactivate:
            self.runner(command)
