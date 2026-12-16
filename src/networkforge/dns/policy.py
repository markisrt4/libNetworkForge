"""! @brief Plan independent local DNS policy routing selectors."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DnsPolicyCommands:
    """! @brief DNS rejection and lookup operations sharing an existing routing table."""

    prepare: tuple[tuple[str, ...], ...]
    activate: tuple[tuple[str, ...], ...]
    deactivate: tuple[tuple[str, ...], ...]


def plan_local_dns(families: frozenset[int], table: int, priority: int) -> DnsPolicyCommands:
    """! @brief Route conventional local DNS through an isolated routing table.

    Reserve four consecutive priorities independently of the LAN rules.
    The caller must establish the dedicated routes before activating lookups.

    @param families Set of IP versions to configure, using 4 and 6.
    @param table Dedicated kernel routing table identifier.
    @param priority First priority in the reserved policy-rule range.
    @return Commands for preparing, enabling, and disabling the DNS lookup rules.
    @exception ValueError If the address families, table, or priority are invalid.
    """
    if not families or not families <= {4, 6}:
        raise ValueError("Invalid DNS address families")
    if not 1000 <= table <= 2147483647 or not 1000 <= priority <= 32763:
        raise ValueError("Invalid DNS routing identifiers")
    prepare: list[tuple[str, ...]] = []
    activate: list[tuple[str, ...]] = []
    deactivate: list[tuple[str, ...]] = []
    for version in (4, 6):
        ip = ("ip", f"-{version}", "rule")
        for offset, protocol in enumerate(("udp", "tcp")):
            selector = ("iif", "lo", "ipproto", protocol, "dport", "53")
            terminal = ("priority", str(priority + 2 * offset + 1), *selector, "unreachable")
            lookup = ("priority", str(priority + 2 * offset), *selector, "lookup", str(table))
            prepare.append((*ip, "add", *terminal))
            if version in families:
                activate.append((*ip, "add", *lookup))
                deactivate.append((*ip, "del", *lookup))
    return DnsPolicyCommands(tuple(prepare), tuple(activate), tuple(deactivate))
