"""! @brief Render DNS advertisement for NetworkManager shared IPv4 DHCP."""

from ipaddress import IPv4Address

from .dhcp_config import DhcpConfigError, render_dns_option
from .vpn_client_plan import ClientPlan
from .vpn_provisioning import VpnProvisioningError


def render_dhcp_dns(plan: ClientPlan) -> str:
    """! @brief Advertise verified IPv4 DNS servers directly to LAN clients.

    @param plan Verified tunnel protection and routing plan.
    @return DHCP and DNS configuration for the protected LAN.
    """
    if not plan.firewall.protect_dns:
        raise VpnProvisioningError("DHCP DNS requires protected client routing")
    servers = tuple(server for server in plan.dns_servers if isinstance(server, IPv4Address))
    if not servers:
        raise VpnProvisioningError("Shared IPv4 LAN requires an IPv4 VPN DNS server")
    if not any(
        network.version == 4 and network.prefixlen == 0 for network in plan.routes.destinations
    ):
        raise VpnProvisioningError("DHCP DNS requires a protected IPv4 default route")
    try:
        return render_dns_option(servers)
    except DhcpConfigError as exc:
        raise VpnProvisioningError(str(exc)) from exc
