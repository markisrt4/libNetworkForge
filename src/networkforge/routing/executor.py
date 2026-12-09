"""! @brief Execute isolated policy routing operations without replacing existing routes."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from ipaddress import IPv4Network, IPv6Network
from typing import Protocol

from .backend import RouteExecutionError, run_ip
from .plan import PolicyRouteCommands
from .verify import verify_family


class ForwardInterfaces(Protocol):
    """! @brief Read-only ingress and egress interface contract."""

    @property
    def lan_interface(self) -> str:
        """! @brief Incoming interface.

        @param self ForwardInterfaces instance.
        @return Linux interface name used for incoming LAN traffic.
        """
        ...

    @property
    def tunnel_interface(self) -> str:
        """! @brief Selected egress interface.

        @param self ForwardInterfaces instance.
        @return Linux interface name used for routed egress.
        """
        ...


class RouteDestinations(Protocol):
    """! @brief Read-only destination inventory contract."""

    @property
    def destinations(self) -> Iterable[IPv4Network | IPv6Network]:
        """! @brief Configured network destinations.

        @param self RouteDestinations instance.
        @return IP networks included in the routing policy.
        """
        ...


__all__ = ["RouteExecutionError", "RouteExecutor", "run_ip"]


@dataclass(slots=True)
class RouteExecutor:
    """! @brief Execute prepared routing commands after external firewall verification."""

    runner: Callable[[tuple[str, ...]], str] = run_ip

    def require_unused(self, table: int, priority: int) -> None:
        """! @brief Reject existing routes and reserved priority collisions.

        @param self RouteExecutor instance.
        @param table Dedicated kernel routing table identifier.
        @param priority First priority in the reserved policy-rule range.
        """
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
                    raise RouteExecutionError("Dedicated routing table is occupied")
            for rule in rules:
                if not isinstance(rule, dict):
                    raise RouteExecutionError("Invalid kernel rule entry")
                if str(rule.get("priority")) in {str(priority), str(priority + 1)}:
                    raise RouteExecutionError("Dedicated rule priority is occupied")
                if str(rule.get("table")) == str(table):
                    raise RouteExecutionError("Dedicated routing table is referenced")

    def prepare(self, plan: PolicyRouteCommands) -> None:
        """! @brief Install terminal rejection rules before tunnel activation.

        @param self RouteExecutor instance.
        @param plan Staged prepare, activate, and deactivate commands for isolated routes.
        """
        for command in plan.prepare:
            self.runner(command)

    def activate(self, plan: PolicyRouteCommands) -> None:
        """! @brief Install tunnel routes; preserve rejection rules on failure.

        @param self RouteExecutor instance.
        @param plan Staged prepare, activate, and deactivate commands for isolated routes.
        """
        for command in plan.activate:
            self.runner(command)

    def deactivate(self, plan: PolicyRouteCommands) -> None:
        """! @brief Remove tunnel routing while retaining terminal rejection rules.

        @param self RouteExecutor instance.
        @param plan Staged prepare, activate, and deactivate commands for isolated routes.
        """
        for command in plan.deactivate:
            self.runner(command)

    def verify(
        self,
        policy: ForwardInterfaces,
        routes: RouteDestinations,
        table: int,
        priority: int,
        *,
        active: bool,
    ) -> None:
        """! @brief Inspect both address families and verify dedicated routing state.

        @param self RouteExecutor instance.
        @param policy Expected LAN and tunnel interfaces for forwarding.
        @param routes Configured destination networks used to derive the address families.
        @param table Dedicated kernel routing table identifier.
        @param priority First priority in the reserved policy-rule range.
        @param active Whether the isolated tunnel routes should be installed.
        """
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
        policy: ForwardInterfaces,
        routes: RouteDestinations,
        table: int,
        priority: int,
    ) -> None:
        """! @brief Remove verified residual routing while retaining terminal rejection.

        @param self RouteExecutor instance.
        @param plan Staged prepare, activate, and deactivate commands for isolated routes.
        @param policy Expected LAN and tunnel interfaces for forwarding.
        @param routes Configured destination networks used to derive the address families.
        @param table Dedicated kernel routing table identifier.
        @param priority First priority in the reserved policy-rule range.
        """
        families = {network.version for network in routes.destinations}
        pending: list[tuple[str, ...]] = []
        missing: list[tuple[str, ...]] = []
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
                missing_terminal=True,
            )
            if not any(rule.get("priority") == priority + 1 for rule in rules):
                missing.extend(command for command in plan.prepare if command[1] == family)
            for command in plan.deactivate:
                if command[1] != family:
                    continue
                if (
                    command[2] == "rule"
                    and any(rule.get("priority") == priority for rule in rules)
                    or command[2] == "route"
                    and dedicated
                ):
                    pending.append(command)
        for command in missing + pending:
            self.runner(command)
        self.verify(policy, routes, table, priority, active=False)

    def activate_verified(
        self,
        plan: PolicyRouteCommands,
        policy: ForwardInterfaces,
        routes: RouteDestinations,
        table: int,
        priority: int,
    ) -> None:
        """! @brief Activate prepared routing and reverse successful additions on failure.

        @param self RouteExecutor instance.
        @param plan Staged prepare, activate, and deactivate commands for isolated routes.
        @param policy Expected LAN and tunnel interfaces for forwarding.
        @param routes Configured destination networks used to derive the address families.
        @param table Dedicated kernel routing table identifier.
        @param priority First priority in the reserved policy-rule range.
        """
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
