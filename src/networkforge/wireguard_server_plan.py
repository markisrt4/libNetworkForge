"""! @brief Validate WireGuard server configuration before host changes."""

from .vpn_config import VpnProtocol
from .vpn_provisioning import VpnProvisioningError, read_private_config
from .vpn_server_config import VpnServerConfig
from .vpn_server_peer import VpnServerPeer, validate_server_peers
from .wireguard_config import WireGuardConfig, parse_wireguard


def validate_wireguard_server(server: VpnServerConfig, content: str) -> WireGuardConfig:
    """! @brief Validate a private source snapshot and peer address ownership.

    @param server Validated server configuration.
    @param content Configuration text, which may contain private credentials.
    @return Parsed WireGuard tunnel after server policy validation.
    """
    if server.profile.protocol is not VpnProtocol.WIREGUARD:
        raise VpnProvisioningError("WireGuard server requires WireGuard protocol")
    tunnel = parse_wireguard(content)
    if tunnel.listen_port != server.listen_port or set(tunnel.addresses) != set(server.addresses):
        raise VpnProvisioningError("WireGuard server settings do not match server intent")
    peers: list[VpnServerPeer] = []
    try:
        for index, peer in enumerate(tunnel.peers):
            if any(network.prefixlen != network.max_prefixlen for network in peer.allowed_ips):
                raise VpnProvisioningError("WireGuard server peers require host routes")
            peers.append(
                VpnServerPeer(
                    f"peer-{index}",
                    tuple(network.network_address for network in peer.allowed_ips),
                )
            )
        validate_server_peers(server, tuple(peers))
    except ValueError:
        raise VpnProvisioningError("Invalid WireGuard server peer address assignment") from None
    return tunnel


def load_wireguard_server(server: VpnServerConfig) -> WireGuardConfig:
    """! @brief Read and validate a private server configuration.

    @param server Validated server configuration.
    @return Validated private WireGuard server configuration.
    """
    return validate_wireguard_server(server, read_private_config(server.profile.config_file))
