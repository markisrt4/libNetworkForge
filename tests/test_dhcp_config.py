"""Tests for reusable DHCP configuration without VPN dependencies."""

from ipaddress import IPv4Address

import pytest

from networkforge.dhcp_config import DhcpConfigError, render_dns_option


def test_ordinary_router_dns() -> None:
    assert render_dns_option((IPv4Address("192.168.1.1"),)) == (
        "dhcp-option=option:dns-server,192.168.1.1\n"
    )


def test_empty_dns() -> None:
    with pytest.raises(DhcpConfigError):
        render_dns_option(())


@pytest.mark.parametrize("address", ["0.0.0.0", "127.0.0.1", "224.0.0.1", "169.254.1.1"])
def test_invalid_dns(address: str) -> None:
    with pytest.raises(DhcpConfigError):
        render_dns_option((IPv4Address(address),))
