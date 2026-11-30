"""! @brief Render DNS advertisement for NetworkManager shared IPv4 DHCP."""

from ipaddress import IPv4Address

from .vpn_client_plan import ClientPlan
from .vpn_provisioning import VpnProvisioningError


def render_dhcp_dns(plan: ClientPlan) -> str:
    """! @brief Advertise verified IPv4 DNS servers directly to LAN clients."""
    if not plan.firewall.protect_dns:
        raise VpnProvisioningError("DHCP DNS requires protected client routing")
    servers = tuple(server for server in plan.dns_servers if isinstance(server, IPv4Address))
    if not servers:
        raise VpnProvisioningError("Shared IPv4 LAN requires an IPv4 VPN DNS server")
    if not any(
        network.version == 4 and network.prefixlen == 0 for network in plan.routes.destinations
    ):
        raise VpnProvisioningError("DHCP DNS requires a protected IPv4 default route")
    if any(
        server.is_unspecified or server.is_loopback or server.is_multicast or server.is_link_local
        for server in servers
    ):
        raise VpnProvisioningError("Invalid DHCP DNS server")
    return "dhcp-option=option:dns-server," + ",".join(map(str, servers)) + "\n"
