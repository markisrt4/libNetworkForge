"""! @brief Verify observed isolated policy routing state."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .backend import RouteExecutionError


def verify_family(
    rules: Sequence[Mapping[str, Any]],
    routes: Sequence[Mapping[str, Any]],
    *,
    lan: str,
    tunnel: str,
    table: int,
    priority: int,
    active: bool,
    partial: bool = False,
    missing_terminal: bool = False,
) -> None:
    """! @brief Require exact dedicated rules and routes for one address family.

    @param rules Observed kernel rules using numeric table identifiers.
    @param routes Observed routes in the dedicated table.
    @param lan Incoming LAN interface.
    @param tunnel Selected egress interface.
    @param table Dedicated table identifier.
    @param priority Lookup rule priority.
    @param active Whether tunnel routing should be present.
    @param partial Allow missing managed lookup rules or routes during recovery.
    @param missing_terminal Allow an absent terminal rule during guarded recovery.
    """
    terminal = [rule for rule in rules if rule.get("priority") == priority + 1]
    lookup = [rule for rule in rules if rule.get("priority") == priority]
    expected_terminal = {
        "priority": priority + 1,
        "src": "all",
        "iif": lan,
        "action": "unreachable",
    }
    numeric_terminal = {**expected_terminal, "action": "7"}
    if terminal not in ([expected_terminal], [numeric_terminal]) and not (
        partial and missing_terminal and not terminal
    ):
        raise RouteExecutionError("Terminal VPN rejection rule differs")
    if any(str(rule.get("table")) == str(table) for rule in rules if rule not in lookup):
        raise RouteExecutionError("Foreign reference to VPN table")
    if not active:
        if lookup or routes:
            raise RouteExecutionError("Inactive VPN has residual routing")
        return
    expected_lookup = {"priority": priority, "src": "all", "iif": lan, "table": table}
    if len(lookup) != 1 and not (partial and not lookup):
        raise RouteExecutionError("VPN lookup rule missing or ambiguous")
    normalized = dict(lookup[0]) if lookup else expected_lookup.copy()
    if str(normalized.get("table")) == str(table):
        normalized["table"] = table
    if normalized != expected_lookup:
        raise RouteExecutionError("VPN lookup rule differs")
    if partial and not routes:
        return
    if len(routes) != 1:
        raise RouteExecutionError("VPN table must contain exactly one route")
    route = routes[0]
    if (
        route.get("dst") != "default"
        or route.get("dev") != tunnel
        or route.get("type", "unicast") != "unicast"
        or route.get("pref", "medium") != "medium"
        or set(route)
        - {"dst", "dev", "type", "table", "protocol", "scope", "flags", "metric", "pref"}
        or route.get("flags", [])
        or str(route.get("table", table)) != str(table)
    ):
        raise RouteExecutionError("VPN default route differs")
