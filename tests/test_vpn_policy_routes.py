"""Tests for isolated VPN policy routing commands."""

from ipaddress import IPv4Network, IPv6Network

import pytest

from networkforge.vpn_firewall import VpnForwardPolicy
from networkforge.vpn_policy_routes import plan_policy_routes
from networkforge.vpn_routes import VpnRoutePlan

POLICY = VpnForwardPolicy("wlan0", "wg0")


def test_ipv4_only_blocks_ipv6() -> None:
    plan = plan_policy_routes(
        POLICY, VpnRoutePlan("wg0", (IPv4Network("0.0.0.0/0"),)), 1000, 2000
    )
    assert plan.prepare == (
        ("ip", "-4", "rule", "add", "priority", "2001", "iif", "wlan0", "unreachable"),
        ("ip", "-6", "rule", "add", "priority", "2001", "iif", "wlan0", "unreachable"),
    )
    assert len(plan.activate) == 2
    assert all(command[1] == "-4" for command in plan.activate)
    assert all("unreachable" not in command for command in plan.deactivate)


def test_dual_stack_isolated_tables() -> None:
    plan = plan_policy_routes(
        POLICY,
        VpnRoutePlan("wg0", (IPv4Network("0.0.0.0/0"), IPv6Network("::/0"))),
        1000,
        2000,
    )
    assert len(plan.activate) == len(plan.deactivate) == 4
    for command in plan.activate:
        assert command[-1] == "1000"
        assert "replace" not in command
    assert plan.activate[0][2:5] == ("route", "add", "default")
    assert plan.activate[1][2:4] == ("rule", "add")


@pytest.mark.parametrize("table,priority", [(254, 2000), (1000, 0), (1000, 32765)])
def test_reserved_identifiers_rejected(table: int, priority: int) -> None:
    with pytest.raises(ValueError):
        plan_policy_routes(
            POLICY, VpnRoutePlan("wg0", (IPv4Network("0.0.0.0/0"),)), table, priority
        )


def test_mismatched_interface_rejected() -> None:
    with pytest.raises(ValueError):
        plan_policy_routes(
            POLICY, VpnRoutePlan("wg1", (IPv4Network("0.0.0.0/0"),)), 1000, 2000
        )


def test_missing_default_rejected() -> None:
    with pytest.raises(ValueError):
        plan_policy_routes(
            POLICY, VpnRoutePlan("wg0", (IPv4Network("10.0.0.0/8"),)), 1000, 2000
        )
