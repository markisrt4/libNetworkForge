"""! @brief Verify independent local DNS routing command planning."""

import pytest

from networkforge.dns.policy import plan_local_dns


def test_dual_stack_dns_policy() -> None:
    plan = plan_local_dns(frozenset({4, 6}), 1000, 2010)
    assert len(plan.prepare) == len(plan.activate) == len(plan.deactivate) == 4
    for version in (4, 6):
        for offset, protocol in enumerate(("udp", "tcp")):
            prefix = ("ip", f"-{version}", "rule")
            selector = ("iif", "lo", "ipproto", protocol, "dport", "53")
            assert (
                *prefix,
                "add",
                "priority",
                str(2011 + 2 * offset),
                *selector,
                "unreachable",
            ) in plan.prepare
            lookup = ("priority", str(2010 + 2 * offset), *selector, "lookup", "1000")
            assert (*prefix, "add", *lookup) in plan.activate
            assert (*prefix, "del", *lookup) in plan.deactivate


def test_ipv4_only_retains_ipv6_rejection() -> None:
    plan = plan_local_dns(frozenset({4}), 1000, 2010)
    assert len(plan.prepare) == 4
    assert len(plan.activate) == len(plan.deactivate) == 2
    assert all(command[1] == "-4" for command in plan.activate + plan.deactivate)


@pytest.mark.parametrize(
    ("families", "table", "priority"),
    [
        (frozenset(), 1000, 2010),
        (frozenset({5}), 1000, 2010),
        (frozenset({4}), 999, 2010),
        (frozenset({4}), 1000, 32764),
    ],
)
def test_invalid_dns_policy(families: frozenset[int], table: int, priority: int) -> None:
    with pytest.raises(ValueError):
        plan_local_dns(families, table, priority)
