"""! @brief Protocol-independent IPv4 DHCP option rendering."""

from ipaddress import IPv4Address

from ..dns.config import DnsConfigError, validate_dns_servers


class DhcpConfigError(ValueError):
    """! @brief Invalid DHCP configuration."""


def render_dns_option(servers: tuple[IPv4Address, ...]) -> str:
    """! @brief Render explicit DNS server advertisement for dnsmasq.

    @param servers Ordered IPv4 addresses to advertise to DHCP clients.
    @return dnsmasq configuration line advertising the supplied servers.
    @exception DhcpConfigError If the address list is empty or contains an unusable address.
    """
    if not servers:
        raise DhcpConfigError("At least one IPv4 DNS server is required")
    if any(not isinstance(server, IPv4Address) for server in servers):
        raise DhcpConfigError("Invalid DHCP DNS server")
    try:
        validate_dns_servers(servers)
    except DnsConfigError as exc:
        raise DhcpConfigError("Invalid DHCP DNS server") from exc
    return "dhcp-option=option:dns-server," + ",".join(map(str, servers)) + "\n"
