"""! @brief Prepare protected client configuration without modifying the host."""

from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network

from .dns_config import DnsConfigError, validate_dns_servers
from .vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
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
    """! @brief Require explicit DNS and a numeric endpoint before protected activation.

    @param profile VPN profile configuration.
    @param tunnel Bound or parsed tunnel configuration.
    @param lan Interface serving the protected LAN.
    @param table Reserved Linux policy routing table number.
    @param priority First reserved Linux routing rule priority.
    @return Verified WireGuard routing and protection plan.
    """
    routes = plan_client_routes(profile, tunnel)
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
    return _build_plan(profile, routes, lan, table, priority)


def plan_protected_openvpn(
    profile: VpnProfileConfig, lan: str, table: int, priority: int, *, ipv6: bool
) -> ClientPlan:
    """! @brief Plan explicit OpenVPN policy routes independently of server push.

    @param profile VPN profile configuration.
    @param lan Interface serving the protected LAN.
    @param table Reserved Linux policy routing table number.
    @param priority First reserved Linux routing rule priority.
    @param ipv6 Whether to configure IPv6 tunnel support.
    @return Verified OpenVPN routing and protection plan.
    """
    if profile.protocol is not VpnProtocol.OPENVPN or profile.role is not VpnRole.CLIENT:
        raise VpnProvisioningError("Expected an OpenVPN client")
    networks = ("0.0.0.0/0", "::/0") if ipv6 else ("0.0.0.0/0",)
    if not ipv6 and any(server.version == 6 for server in profile.dns_servers):
        raise VpnProvisioningError("IPv6 DNS requires an IPv6 tunnel")
    routes = VpnRoutePlan(profile.interface, tuple(map(ip_network, networks)))
    return _build_plan(profile, routes, lan, table, priority)


def _build_plan(
    profile: VpnProfileConfig, routes: VpnRoutePlan, lan: str, table: int, priority: int
) -> ClientPlan:
    if not profile.kill_switch or not profile.dns_servers:
        raise VpnProvisioningError("Protected client requires kill switch and explicit DNS")
    try:
        validate_dns_servers(profile.dns_servers)
    except DnsConfigError as exc:
        raise VpnProvisioningError("Invalid protected client DNS address") from exc
    firewall = VpnForwardPolicy(
        lan,
        profile.interface,
        protect_dns=True,
        masquerade_ipv4=any(network.version == 4 for network in routes.destinations),
    )
    commands = plan_policy_routes(firewall, routes, table, priority)
    return ClientPlan(firewall, routes, commands, table, priority, profile.dns_servers)
