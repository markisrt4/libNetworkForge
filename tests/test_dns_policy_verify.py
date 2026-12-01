"""! @brief Exercise valid and invalid DNS policy inventories."""

import pytest

from networkforge.dns.policy_verify import verify_local_dns
from networkforge.routing.backend import RouteExecutionError


def inventory(active: bool = True) -> list[dict[str, object]]:
    """! @brief Construct a representative kernel inventory."""
    rules: list[dict[str, object]] = []
    for offset, protocol in enumerate(("ipproto-17", "ipproto-6")):
        base = {"src": "all", "iif": "lo", "ipproto": protocol, "dport": "53"}
        if active:
            rules.append({**base, "priority": 2010 + offset * 2, "table": "1000"})
        rules.append({**base, "priority": 2011 + offset * 2, "action": "7"})
    return rules


@pytest.mark.parametrize("active", [True, False])
def test_valid_inventory(active: bool) -> None:
    verify_local_dns(inventory(active), table=1000, priority=2010, active=active)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("iif", "eth0"),
        ("ipproto", "tcp"),
        ("dport", 54),
        ("table", 1001),
        ("src", "192.0.2.0/24"),
        ("fwmark", 1),
        ("sport", 53),
    ],
)
def test_modified_lookup(field: str, value: object) -> None:
    rules = inventory()
    rules[0][field] = value
    with pytest.raises(RouteExecutionError):
        verify_local_dns(rules, table=1000, priority=2010, active=True)


@pytest.mark.parametrize("index", range(4))
def test_missing_rule(index: int) -> None:
    rules = inventory()
    del rules[index]
    with pytest.raises(RouteExecutionError):
        verify_local_dns(rules, table=1000, priority=2010, active=True)


@pytest.mark.parametrize("index", range(4))
def test_duplicate_priority(index: int) -> None:
    rules = inventory()
    rules.append(rules[index].copy())
    with pytest.raises(RouteExecutionError):
        verify_local_dns(rules, table=1000, priority=2010, active=True)


def test_inactive_residual_lookup() -> None:
    with pytest.raises(RouteExecutionError):
        verify_local_dns(inventory(), table=1000, priority=2010, active=False)


def test_modified_terminal() -> None:
    rules = inventory()
    rules[1]["action"] = "blackhole"
    with pytest.raises(RouteExecutionError):
        verify_local_dns(rules, table=1000, priority=2010, active=True)
