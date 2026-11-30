"""! @brief Prepare protected client configuration without modifying the host."""

from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, ip_address

from .vpn_config import VpnProfileConfig
from .vpn_firewall import VpnForwardPolicy
from .vpn_policy_routes import PolicyRouteCommands, plan_policy_routes
from .vpn_provisioning import VpnProvisioningError
from .vpn_routes import VpnRoutePlan, plan_client_routes
from .wireguard_config import WireGuardConfig


@dataclass(frozen=True, slots=True)
class ClientPlan:
    """! @brief Validated protection and routing intent."""

    firewall: VpnForwardPolicy
    routes: VpnRoutePlan
    commands: PolicyRouteCommands
    table: int
    priority: int
    dns_servers: tuple[IPv4Address | IPv6Address, ...] = ()


def plan_protected_client(
    profile: VpnProfileConfig,
    tunnel: WireGuardConfig,
    lan: str,
    table: int,
    priority: int,
) -> ClientPlan:
    """! @brief Require explicit DNS and a numeric endpoint before protected activation."""
    routes = plan_client_routes(profile, tunnel)
    if not profile.kill_switch or not profile.dns_servers:
        raise VpnProvisioningError("Protected client requires kill switch and explicit DNS")
    endpoint = tunnel.peers[0].endpoint
    if endpoint is None:
        raise VpnProvisioningError("Missing endpoint")
    host = endpoint.rpartition(":")[0].removeprefix("[").removesuffix("]")
    try:
        address = ip_address(host)
    except ValueError:
        raise VpnProvisioningError("Protected client requires a numeric endpoint") from None
    if address.is_unspecified or address.is_multicast or address.is_loopback:
        raise VpnProvisioningError("Invalid protected client endpoint")
    for server in profile.dns_servers:
        if (
            server.is_unspecified
            or server.is_multicast
            or server.is_loopback
            or server.is_link_local
        ):
            raise VpnProvisioningError("Invalid protected client DNS address")
    firewall = VpnForwardPolicy(
        lan,
        profile.interface,
        protect_dns=True,
        masquerade_ipv4=any(network.version == 4 for network in routes.destinations),
    )
    commands = plan_policy_routes(firewall, routes, table, priority)
    return ClientPlan(firewall, routes, commands, table, priority, profile.dns_servers)
