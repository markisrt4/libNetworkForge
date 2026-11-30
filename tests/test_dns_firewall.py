"""Tests for shared DNS firewall semantics."""

import pytest

from networkforge.dns_firewall import dns_guard_inventory, render_dns_guard


def test_render_dns_guard() -> None:
    assert render_dns_guard("lan0", "wan0") == (
        "    chain dns_input {\n"
        "        type filter hook input priority -10; policy accept;\n"
        '        iifname "lan0" udp dport 53 drop\n'
        '        iifname "lan0" tcp dport 53 drop\n'
        "    }\n"
        "    chain dns_output {\n"
        "        type filter hook output priority -10; policy accept;\n"
        '        oifname != "wan0" udp dport 53 drop\n'
        '        oifname != "wan0" tcp dport 53 drop\n'
        "    }\n"
    )


def test_inventory() -> None:
    entries = dns_guard_inventory("lan0", "wan0", family="inet", table="router")
    assert len(entries) == 6
    assert all(value["table"] == "router" for _, value in entries)
    rules = [value for kind, value in entries if kind == "rule"]
    assert [rule["expr"][0]["match"]["op"] for rule in rules] == ["==", "==", "!=", "!="]
    assert all(rule["expr"][1]["match"]["right"] == 53 for rule in rules)
    assert all(rule["expr"][-1] == {"drop": None} for rule in rules)


@pytest.mark.parametrize("ingress,egress", [("lan0", "lan0"), ('bad"name', "wan0")])
def test_invalid_interfaces(ingress: str, egress: str) -> None:
    with pytest.raises(ValueError):
        render_dns_guard(ingress, egress)
    with pytest.raises(ValueError):
        dns_guard_inventory(ingress, egress, family="inet", table="router")
