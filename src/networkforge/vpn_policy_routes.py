"""! @brief Build isolated LAN policy routing commands for full-tunnel VPN clients."""

from __future__ import annotations

from .routing_plan import PolicyRouteCommands, plan_isolated_routes
from .vpn_firewall import VpnForwardPolicy
from .vpn_routes import VpnRoutePlan


__all__ = ["PolicyRouteCommands", "plan_policy_routes"]


def plan_policy_routes(
    policy: VpnForwardPolicy,
    routes: VpnRoutePlan,
    table: int,
    priority: int,
) -> PolicyRouteCommands:
    """! @brief Plan LAN-only policy routing with no fallback to the upstream default.
    @param policy LAN and tunnel interface configuration.
    @param routes Validated full-tunnel destinations.
    @param table Dedicated routing table number.
    @param priority First of two consecutive reserved rule priorities.
    @return Ordered preparation, activation and deactivation operations.
    """
    if routes.interface != policy.tunnel_interface:
        raise ValueError("Route plan and firewall tunnel differ")
    if not 1000 <= table <= 2147483647 or not 1000 <= priority <= 32764:
        raise ValueError("Invalid dedicated routing table or rule priority")
    families = {network.version for network in routes.destinations if network.prefixlen == 0}
    if not families or any(network.version not in families for network in routes.destinations):
        raise ValueError("Route plan requires a default for every configured family")
    return plan_isolated_routes(policy.lan_interface, routes.interface, families, table, priority)
