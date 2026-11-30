"""! @brief Build isolated LAN policy routing commands for full-tunnel VPN clients."""

from __future__ import annotations

from dataclasses import dataclass

from .vpn_firewall import VpnForwardPolicy
from .vpn_routes import VpnRoutePlan


@dataclass(frozen=True, slots=True)
class PolicyRouteCommands:
    """! @brief Ordered kernel operations; execution requires verified firewall protection."""

    prepare: tuple[tuple[str, ...], ...]
    activate: tuple[tuple[str, ...], ...]
    deactivate: tuple[tuple[str, ...], ...]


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
    prepare: list[tuple[str, ...]] = []
    activate: list[tuple[str, ...]] = []
    deactivate: list[tuple[str, ...]] = []
    for version in (4, 6):
        ip = ("ip", f"-{version}")
        selector = ("iif", policy.lan_interface)
        # Install terminal rejection before allowing lookup of the dedicated table.
        prepare.append(
            (*ip, "rule", "add", "priority", str(priority + 1), *selector, "unreachable")
        )
        if version not in families:
            continue
        activate.extend(
            [
                (*ip, "route", "add", "default", "dev", routes.interface, "table", str(table)),
                (*ip, "rule", "add", "priority", str(priority), *selector, "lookup", str(table)),
            ]
        )
        deactivate.extend(
            [
                (*ip, "rule", "del", "priority", str(priority), *selector, "lookup", str(table)),
                (*ip, "route", "del", "default", "dev", routes.interface, "table", str(table)),
            ]
        )
    return PolicyRouteCommands(tuple(prepare), tuple(activate), tuple(deactivate))
