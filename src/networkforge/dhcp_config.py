"""! @brief Protocol-independent IPv4 DHCP option rendering."""

from ipaddress import IPv4Address


class DhcpConfigError(ValueError):
    """! @brief Invalid DHCP configuration."""


def render_dns_option(servers: tuple[IPv4Address, ...]) -> str:
    """! @brief Render explicit DNS server advertisement for dnsmasq."""
    if not servers:
        raise DhcpConfigError("At least one IPv4 DNS server is required")
    if any(
        server.is_unspecified or server.is_loopback or server.is_multicast or server.is_link_local
        for server in servers
    ):
        raise DhcpConfigError("Invalid DHCP DNS server")
    return "dhcp-option=option:dns-server," + ",".join(map(str, servers)) + "\n"
