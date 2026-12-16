"""! @brief Common fail-closed interface policy routing command planning."""

from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from ..firewall.rules import validate_interface


@dataclass(frozen=True, slots=True)
class PolicyRouteCommands:
    """! @brief Ordered kernel operations; execution requires verified firewall protection."""

    prepare: tuple[tuple[str, ...], ...]
    activate: tuple[tuple[str, ...], ...]
    deactivate: tuple[tuple[str, ...], ...]


def plan_isolated_routes(
    ingress: str,
    egress: str,
    families: AbstractSet[int],
    table: int,
    priority: int,
) -> PolicyRouteCommands:
    """! @brief Plan dedicated default routes with terminal rejection.

    @param ingress Linux interface name for incoming LAN traffic.
    @param egress Linux interface name for the permitted outbound traffic.
    @param families Set of IP versions to configure, using 4 and 6.
    @param table Dedicated kernel routing table identifier.
    @param priority First priority in the reserved policy-rule range.
    @return Commands to stage rejection, activate routes, and tear them down.
    @exception ValueError If the interfaces, address families, table, or priority are invalid.
    """
    validate_interface(ingress)
    validate_interface(egress)
    if ingress == egress:
        raise ValueError("Routing interfaces must differ")
    if not families or not families <= {4, 6}:
        raise ValueError("Invalid routing address families")
    if not 1000 <= table <= 2147483647 or not 1000 <= priority <= 32764:
        raise ValueError("Invalid dedicated routing table or rule priority")
    prepare: list[tuple[str, ...]] = []
    activate: list[tuple[str, ...]] = []
    deactivate: list[tuple[str, ...]] = []
    for version in (4, 6):
        ip = ("ip", f"-{version}")
        selector = ("iif", ingress)
        # Install terminal rejection before allowing lookup of the dedicated table.
        prepare.append(
            (*ip, "rule", "add", "priority", str(priority + 1), *selector, "unreachable")
        )
        if version not in families:
            continue
        activate.extend(
            [
                (*ip, "route", "add", "default", "dev", egress, "table", str(table)),
                (*ip, "rule", "add", "priority", str(priority), *selector, "lookup", str(table)),
            ]
        )
        deactivate.extend(
            [
                (*ip, "rule", "del", "priority", str(priority), *selector, "lookup", str(table)),
                (*ip, "route", "del", "default", "dev", egress, "table", str(table)),
            ]
        )
    return PolicyRouteCommands(tuple(prepare), tuple(activate), tuple(deactivate))
