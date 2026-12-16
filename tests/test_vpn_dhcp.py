"""Tests for VPN DHCP DNS advertisement."""

from dataclasses import replace
from ipaddress import IPv4Address, IPv4Network, IPv6Address

import pytest

from networkforge.vpn_client_plan import ClientPlan
from networkforge.vpn_dhcp import render_dhcp_dns
from networkforge.vpn_firewall import VpnForwardPolicy
from networkforge.vpn_policy_routes import plan_policy_routes
from networkforge.vpn_provisioning import VpnProvisioningError
from networkforge.vpn_routes import VpnRoutePlan

POLICY = VpnForwardPolicy("wlan0", "wg0", protect_dns=True)
ROUTES = VpnRoutePlan("wg0", (IPv4Network("0.0.0.0/0"),))
PLAN = ClientPlan(
    POLICY,
    ROUTES,
    plan_policy_routes(POLICY, ROUTES, 1000, 2000),
    1000,
    2000,
    (IPv4Address("10.8.0.1"), IPv4Address("10.8.0.2")),
)


def test_advertise_ipv4_dns() -> None:
    assert render_dhcp_dns(PLAN) == "dhcp-option=option:dns-server,10.8.0.1,10.8.0.2\n"


def test_ignore_ipv6_for_ipv4_dhcp() -> None:
    plan = replace(PLAN, dns_servers=(*PLAN.dns_servers, IPv6Address("fd00::1")))
    assert render_dhcp_dns(plan) == render_dhcp_dns(PLAN)


@pytest.mark.parametrize("servers", [(), (IPv6Address("fd00::1"),)])
def test_requires_ipv4_dns(servers: tuple[IPv6Address, ...]) -> None:
    with pytest.raises(VpnProvisioningError, match="IPv4 VPN DNS"):
        render_dhcp_dns(replace(PLAN, dns_servers=servers))


@pytest.mark.parametrize("address", ["0.0.0.0", "127.0.0.1", "224.0.0.1", "169.254.1.1"])
def test_reject_unsafe_dns(address: str) -> None:
    with pytest.raises(VpnProvisioningError, match="Invalid DHCP DNS"):
        render_dhcp_dns(replace(PLAN, dns_servers=(IPv4Address(address),)))


def test_requires_dns_protection() -> None:
    with pytest.raises(VpnProvisioningError, match="protected client routing"):
        render_dhcp_dns(replace(PLAN, firewall=replace(POLICY, protect_dns=False)))


def test_requires_default_route() -> None:
    routes = VpnRoutePlan("wg0", (IPv4Network("10.0.0.0/8"),))
    with pytest.raises(VpnProvisioningError, match="default route"):
        render_dhcp_dns(replace(PLAN, routes=routes))
