"""! @brief Execute VPN policy routing operations without replacing existing routes."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

from .vpn_firewall import VpnForwardPolicy
from .vpn_policy_routes import PolicyRouteCommands
from .vpn_routes import VpnRoutePlan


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
                    self.runner(("ip", family, "-N", "-j", "route", "show", "table", "all"))
                )
                rules = json.loads(self.runner(("ip", family, "-N", "-j", "rule", "show")))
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

    def verify(
        self,
        policy: VpnForwardPolicy,
        routes: VpnRoutePlan,
        table: int,
        priority: int,
        *,
        active: bool,
    ) -> None:
        """! @brief Inspect both address families and verify dedicated routing state."""
        from .vpn_route_verify import verify_family

        families = {network.version for network in routes.destinations}
        for version in (4, 6):
            family = f"-{version}"
            try:
                rules = json.loads(self.runner(("ip", family, "-N", "-j", "rule", "show")))
                inventory = json.loads(
                    self.runner(("ip", family, "-N", "-j", "route", "show", "table", "all"))
                )
            except (ValueError, TypeError) as exc:
                raise RouteExecutionError("Invalid kernel routing inventory") from exc
            if not isinstance(rules, list) or not isinstance(inventory, list):
                raise RouteExecutionError("Invalid kernel routing inventory")
            if any(not isinstance(entry, dict) for entry in rules + inventory):
                raise RouteExecutionError("Invalid kernel routing entry")
            dedicated = [entry for entry in inventory if str(entry.get("table")) == str(table)]
            verify_family(
                rules,
                dedicated,
                lan=policy.lan_interface,
                tunnel=policy.tunnel_interface,
                table=table,
                priority=priority,
                active=active and version in families,
            )

    def reconcile(
        self,
        plan: PolicyRouteCommands,
        policy: VpnForwardPolicy,
        routes: VpnRoutePlan,
        table: int,
        priority: int,
    ) -> None:
        """! @brief Remove verified residual routing while retaining terminal rejection."""
        from .vpn_route_verify import verify_family

        families = {network.version for network in routes.destinations}
        pending: list[tuple[str, ...]] = []
        for version in (4, 6):
            family = f"-{version}"
            try:
                rules = json.loads(self.runner(("ip", family, "-N", "-j", "rule", "show")))
                inventory = json.loads(
                    self.runner(("ip", family, "-N", "-j", "route", "show", "table", "all"))
                )
            except (ValueError, TypeError) as exc:
                raise RouteExecutionError("Invalid kernel routing inventory") from exc
            if not isinstance(rules, list) or not isinstance(inventory, list):
                raise RouteExecutionError("Invalid kernel routing inventory")
            if any(not isinstance(entry, dict) for entry in rules + inventory):
                raise RouteExecutionError("Invalid kernel routing entry")
            dedicated = [entry for entry in inventory if str(entry.get("table")) == str(table)]
            verify_family(
                rules,
                dedicated,
                lan=policy.lan_interface,
                tunnel=policy.tunnel_interface,
                table=table,
                priority=priority,
                active=version in families,
                partial=True,
            )
            for command in plan.deactivate:
                if command[1] != family:
                    continue
                if command[2] == "rule" and any(
                    rule.get("priority") == priority for rule in rules
                ):
                    pending.append(command)
                elif command[2] == "route" and dedicated:
                    pending.append(command)
        for command in pending:
            self.runner(command)
        self.verify(policy, routes, table, priority, active=False)

    def activate_verified(
        self,
        plan: PolicyRouteCommands,
        policy: VpnForwardPolicy,
        routes: VpnRoutePlan,
        table: int,
        priority: int,
    ) -> None:
        """! @brief Activate prepared routing and reverse successful additions on failure."""
        self.verify(policy, routes, table, priority, active=False)
        applied: list[tuple[str, ...]] = []
        try:
            for command in plan.activate:
                self.runner(command)
                applied.append(command)
            self.verify(policy, routes, table, priority, active=True)
        except RouteExecutionError:
            failed = False
            for command in reversed(applied):
                inverse = (*command[:3], "del", *command[4:])
                try:
                    self.runner(inverse)
                except RouteExecutionError:
                    failed = True
            if failed:
                raise RouteExecutionError("Routing rollback incomplete; retain firewall") from None
            self.verify(policy, routes, table, priority, active=False)
            raise
