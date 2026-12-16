"""! @brief Common DNS server address validation."""

from ipaddress import IPv4Address, IPv6Address


class DnsConfigError(ValueError):
    """! @brief Invalid DNS server configuration."""


def validate_dns_servers(servers: tuple[IPv4Address | IPv6Address, ...]) -> None:
    """! @brief Require explicit usable unicast DNS server addresses.

    @param servers Explicit ordered IPv4 or IPv6 DNS server addresses.
    @exception DnsConfigError If no servers are configured or an address is unusable.
    """
    if not servers:
        raise DnsConfigError("At least one DNS server is required")
    for server in servers:
        if (
            not isinstance(server, (IPv4Address, IPv6Address))
            or server.is_unspecified
            or server.is_loopback
            or server.is_multicast
            or server.is_link_local
        ):
            raise DnsConfigError("Invalid DNS server address")
