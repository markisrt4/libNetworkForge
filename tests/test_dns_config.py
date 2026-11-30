"""Tests for hardware-independent DNS server validation."""

from ipaddress import ip_address

import pytest

from networkforge.dns_config import DnsConfigError, validate_dns_servers


def test_dual_stack_servers() -> None:
    validate_dns_servers((ip_address("192.0.2.53"), ip_address("2001:db8::53")))


def test_empty_servers() -> None:
    with pytest.raises(DnsConfigError):
        validate_dns_servers(())


@pytest.mark.parametrize(
    "address",
    ["0.0.0.0", "127.0.0.1", "224.0.0.1", "169.254.1.1", "::", "::1", "ff02::1", "fe80::1"],
)
def test_unusable_servers(address: str) -> None:
    with pytest.raises(DnsConfigError):
        validate_dns_servers((ip_address(address),))
