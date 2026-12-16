"""! @brief Render inactive NetworkManager WireGuard profiles."""

from __future__ import annotations

from .vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from .vpn_provisioning import VpnProvisioningError, vpn_profile_uuid
from .wireguard_config import parse_wireguard


def render_wireguard(profile: VpnProfileConfig, content: str) -> str:
    """! @brief Render a validated private keyfile without activating it.
    @param profile Managed VPN profile configuration.
    @param content WireGuard configuration text; never logged.
    @return NetworkManager keyfile containing secrets.
    """
    if profile.protocol is not VpnProtocol.WIREGUARD:
        raise VpnProvisioningError("Expected a WireGuard profile")
    tunnel = parse_wireguard(content)
    role_prefix = "server-" if profile.role is VpnRole.SERVER else ""
    lines = [
        "[connection]",
        f"id=networkforge-vpn-{role_prefix}{profile.name}",
        f"uuid={vpn_profile_uuid(profile)}",
        "type=wireguard",
        f"interface-name={profile.interface}",
        "autoconnect=false",
        "",
        "[wireguard]",
        f"private-key={tunnel.private_key}",
        "private-key-flags=0",
        f"listen-port={tunnel.listen_port}",
        "peer-routes=false",
    ]
    for peer in tunnel.peers:
        lines.extend(
            [
                "",
                f"[wireguard-peer.{peer.public_key}]",
                "allowed-ips=" + ";".join(str(network) for network in peer.allowed_ips) + ";",
                f"persistent-keepalive={peer.keepalive}",
            ]
        )
        if peer.endpoint:
            lines.append(f"endpoint={peer.endpoint}")
        if peer.preshared_key:
            lines.extend([f"preshared-key={peer.preshared_key}", "preshared-key-flags=0"])
    for version in (4, 6):
        addresses = [address for address in tunnel.addresses if address.version == version]
        lines.extend(
            [
                "",
                f"[ipv{version}]",
                "method=manual" if addresses else "method=disabled",
                "never-default=true",
            ]
        )
        for index, address in enumerate(addresses, start=1):
            lines.append(f"address{index}={address}")
    return "\n".join(lines) + "\n"
