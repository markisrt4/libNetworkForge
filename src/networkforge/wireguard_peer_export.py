"""! @brief Render and privately publish WireGuard client enrollment profiles."""

from ipaddress import IPv4Network, IPv6Network
from pathlib import Path

from .atomic_files import write_private_no_replace
from .vpn_server_config import VpnServerConfig
from .vpn_server_peer import VpnServerPeer, validate_server_peers
from .wireguard_config import parse_wireguard
from .wireguard_keys import WireGuardKeyPair


def render_client_profile(
    server: VpnServerConfig,
    peer: VpnServerPeer,
    keys: WireGuardKeyPair,
    server_public_key: str,
    endpoint: str,
    routes: tuple[IPv4Network | IPv6Network, ...],
    preshared_key: str | None = None,
) -> str:
    """! @brief Render an enrollment profile with explicitly selected routes.

    @param server Validated server configuration.
    @param peer Validated peer identity and address allocation.
    @param keys WireGuard peer key pair.
    @param server_public_key Public key of the WireGuard server.
    @param endpoint Public VPN endpoint supplied to the client.
    @param routes Networks to route through the exported tunnel.
    @param preshared_key Optional shared WireGuard secret.
    @return WireGuard client configuration with assigned addresses.
    """
    validate_server_peers(server, (peer,))
    if not routes:
        raise ValueError("Client requires explicit routes")
    if any(
        "\n" in value or "\r" in value or "#" in value
        for value in (keys.private_key, server_public_key, endpoint, preshared_key or "")
    ):
        raise ValueError("Invalid WireGuard enrollment field")
    lines = [
        "[Interface]",
        f"PrivateKey={keys.private_key}",
        "Address=" + ",".join(f"{address}/{address.max_prefixlen}" for address in peer.addresses),
        "",
        "[Peer]",
        f"PublicKey={server_public_key}",
        f"Endpoint={endpoint}",
        "AllowedIPs=" + ",".join(str(route) for route in routes),
        "PersistentKeepalive=25",
    ]
    if preshared_key is not None:
        lines.append(f"PresharedKey={preshared_key}")
    content = "\n".join(lines) + "\n"
    parse_wireguard(content)
    return content


def export_client_profile(destination: Path, content: str) -> None:
    """! @brief Publish a private enrollment profile without overwriting existing files.

    @param destination Path to publish the output.
    @param content Configuration text, which may contain private credentials.
    """
    parse_wireguard(content)
    write_private_no_replace(destination, content, prefix=".wg-client-")
