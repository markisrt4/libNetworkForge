"""! @brief Verify reserved local DNS policy routing rules."""

from collections.abc import Mapping, Sequence
from typing import Any

from ..routing.backend import RouteExecutionError


def verify_local_dns(
    rules: Sequence[Mapping[str, Any]],
    *,
    table: int,
    priority: int,
    active: bool,
) -> None:
    """! @brief Verify one address family's reserved DNS selectors exactly.

    @param rules Observed JSON policy-rule inventory for this address family.
    @param table Dedicated kernel routing table identifier.
    @param priority First priority in the reserved policy-rule range.
    @param active Whether the dedicated lookup rules should be present.
    @exception RouteExecutionError If the reserved rules differ from the expected policy.
    """
    if not 1000 <= table <= 2147483647 or not 1000 <= priority <= 32763:
        raise ValueError("Invalid DNS routing identifiers")
    for offset, protocol in enumerate((17, 6)):
        aliases = {str(protocol), f"ipproto-{protocol}", "udp" if offset == 0 else "tcp"}
        for terminal in (False, True):
            number = priority + 2 * offset + int(terminal)
            selected = [rule for rule in rules if rule.get("priority") == number]
            if not terminal and not active:
                if selected:
                    raise RouteExecutionError("Inactive DNS lookup priority is occupied")
                continue
            if len(selected) != 1:
                raise RouteExecutionError("DNS policy rule missing or ambiguous")
            observed = dict(selected[0])
            if str(observed.get("ipproto")) in aliases:
                observed["ipproto"] = protocol
            if str(observed.get("dport")) == "53":
                observed["dport"] = 53
            expected = {
                "priority": number,
                "src": "all",
                "iif": "lo",
                "ipproto": protocol,
                "dport": 53,
            }
            if terminal:
                if str(observed.get("action")) in {"7", "unreachable"}:
                    observed["action"] = "unreachable"
                expected["action"] = "unreachable"
            else:
                if str(observed.get("table")) == str(table):
                    observed["table"] = table
                expected["table"] = table
            if observed != expected:
                raise RouteExecutionError("DNS policy rule differs")
