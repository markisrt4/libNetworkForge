"""! @brief Validate full-tunnel client routing intent before runtime changes."""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Network, IPv6Network

from .vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from .vpn_provisioning import VpnProvisioningError
from .wireguard_config import WireGuardConfig


@dataclass(frozen=True, slots=True)
class VpnRoutePlan:
    """! @brief Explicit tunnel destinations; not evidence of installed routes."""

    interface: str
    destinations: tuple[IPv4Network | IPv6Network, ...]


def plan_client_routes(profile: VpnProfileConfig, tunnel: WireGuardConfig) -> VpnRoutePlan:
    """! @brief Validate a single-peer full-tunnel WireGuard client.
    @param profile Managed VPN configuration.
    @param tunnel Parsed WireGuard settings.
    @return Intended routes, without modifying the kernel.
    """
    if profile.protocol is not VpnProtocol.WIREGUARD or profile.role is not VpnRole.CLIENT:
        raise VpnProvisioningError("Expected a WireGuard client")
    if len(tunnel.peers) != 1 or not tunnel.peers[0].endpoint:
        raise VpnProvisioningError("Full-tunnel client requires one peer with an endpoint")
    networks = tunnel.peers[0].allowed_ips
    versions = {address.version for address in tunnel.addresses}
    defaults = {network.version for network in networks if network.prefixlen == 0}
    if versions != defaults or not versions:
        raise VpnProvisioningError("Each tunnel address family requires a default route")
    if any(network.version not in versions for network in networks):
        raise VpnProvisioningError("Allowed network has no tunnel address family")
    if any(server.version not in versions for server in profile.dns_servers):
        raise VpnProvisioningError("DNS server has no tunnel address family")
    return VpnRoutePlan(profile.interface, networks)
