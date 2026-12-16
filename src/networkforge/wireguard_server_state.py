"""! @brief WireGuard server state and enrollment credential encoding."""

from dataclasses import dataclass, field
from ipaddress import ip_address, ip_interface, ip_network
from pathlib import Path
from typing import Any

from .vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from .vpn_server_config import VpnServerConfig
from .vpn_server_peer import VpnServerPeer, validate_server_peers
from .vpn_server_policy import ServerAccess
from .wireguard_keys import WireGuardKeyPair


@dataclass(frozen=True, slots=True)
class Enrollment:
    """! @brief Persistent peer identity, credentials and revocation status."""

    peer: VpnServerPeer
    keys: WireGuardKeyPair = field(repr=False)
    preshared: str = field(repr=False)
    revoked: bool = False


@dataclass(frozen=True, slots=True)
class WireGuardServerState:
    """! @brief Desired server configuration and enrollment snapshot."""

    config: VpnServerConfig
    access: ServerAccess
    keys: WireGuardKeyPair = field(repr=False)
    peers: tuple[Enrollment, ...] = ()

    def __post_init__(self) -> None:
        """! @brief Validate the complete allocation and access policy.

        @param self Instance performing the operation.
        """
        self.access.validate(self.config)
        if self.config.profile.protocol is not VpnProtocol.WIREGUARD:
            raise ValueError("Expected a WireGuard server profile")
        if any(type(entry.revoked) is not bool for entry in self.peers):
            raise ValueError("Invalid peer revocation state")
        public_keys = {entry.keys.public_key for entry in self.peers}
        if len(public_keys) != len(self.peers) or self.keys.public_key in public_keys:
            raise ValueError("Duplicate WireGuard public key")
        validate_server_peers(self.config, tuple(entry.peer for entry in self.peers))

    def source(self) -> str:
        """! @brief Render only active enrollments into the server configuration.

        @param self Instance performing the operation.
        @return WireGuard configuration for the active enrollments.
        """
        lines = [
            "[Interface]",
            f"PrivateKey={self.keys.private_key}",
            f"ListenPort={self.config.listen_port}",
            "Address=" + ",".join(map(str, self.config.addresses)),
        ]
        for entry in self.peers:
            if entry.revoked:
                continue
            routes = ",".join(f"{ip}/{ip.max_prefixlen}" for ip in entry.peer.addresses)
            lines.extend(
                (
                    "",
                    "[Peer]",
                    f"PublicKey={entry.keys.public_key}",
                    f"PresharedKey={entry.preshared}",
                    f"AllowedIPs={routes}",
                )
            )
        return "\n".join(lines) + "\n"

    def encode(self) -> dict[str, Any]:
        """! @brief Encode the state for private storage.

        @param self Instance performing the operation.
        @return Serializable private server state.
        """
        config = self.config
        access = self.access
        return {
            "name": config.profile.name,
            "interface": config.profile.interface,
            "port": config.listen_port,
            "addresses": list(map(str, config.addresses)),
            "allow_lan": config.allow_lan,
            "allow_peer_forwarding": config.allow_peer_forwarding,
            "ingress": access.ingress,
            "uplink": access.uplink,
            "lan": access.lan,
            "lan_networks": list(map(str, access.lan_networks)),
            "masquerade": access.masquerade,
            "private": self.keys.private_key,
            "public": self.keys.public_key,
            "peers": [
                {
                    "name": entry.peer.name,
                    "addresses": list(map(str, entry.peer.addresses)),
                    "private": entry.keys.private_key,
                    "public": entry.keys.public_key,
                    "preshared": entry.preshared,
                    "revoked": entry.revoked,
                }
                for entry in self.peers
            ],
        }


def decode_state(path: Path, data: dict[str, Any]) -> WireGuardServerState:
    """! @brief Restore typed configuration from the private registry.

    @param path Path associated with the stored configuration.
    @param data Decoded persistent state.
    @return Validated WireGuard server state.
    """
    profile = VpnProfileConfig(
        data["name"], data["interface"], VpnProtocol.WIREGUARD, VpnRole.SERVER, path
    )
    config = VpnServerConfig(
        profile,
        data["port"],
        tuple(map(ip_interface, data["addresses"])),
        data["allow_lan"],
        data["uplink"] is not None,
        data["allow_peer_forwarding"],
    )
    access = ServerAccess(
        data["ingress"],
        data["uplink"],
        data["lan"],
        tuple(map(ip_network, data["lan_networks"])),
        data["masquerade"],
    )
    peers = tuple(
        Enrollment(
            VpnServerPeer(item["name"], tuple(map(ip_address, item["addresses"]))),
            WireGuardKeyPair(item["private"], item["public"]),
            item["preshared"],
            item["revoked"],
        )
        for item in data["peers"]
    )
    return WireGuardServerState(
        config, access, WireGuardKeyPair(data["private"], data["public"]), peers
    )
