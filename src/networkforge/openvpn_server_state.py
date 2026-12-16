"""! @brief Persistent OpenVPN server, CA, and enrollment snapshot."""

import re
from dataclasses import dataclass, field
from ipaddress import ip_address, ip_interface, ip_network
from pathlib import Path
from typing import Any

from .openvpn_pki import Certificate
from .vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from .vpn_server_config import VpnServerConfig
from .vpn_server_peer import VpnServerPeer, validate_server_peers
from .vpn_server_policy import ServerAccess

SERVER_IDENTITY = "networkforge-openvpn-server"


@dataclass(frozen=True, slots=True)
class OpenVpnEnrollment:
    """! @brief Named allocation with a per-issuance certificate identity."""

    peer: VpnServerPeer
    identity: str
    certificate: Certificate | None = field(repr=False)

    def __post_init__(self) -> None:
        """! @brief Keep certificate identities safe as CCD filenames.

        @param self Instance performing the operation.
        """
        if not re.fullmatch(r"nf-[0-9a-f]{32}", self.identity):
            raise ValueError("Invalid OpenVPN certificate identity")


@dataclass(frozen=True, slots=True)
class OpenVpnState:
    """! @brief Desired server state including private credentials."""

    config: VpnServerConfig
    access: ServerAccess
    authority: Certificate = field(repr=False)
    server: Certificate = field(repr=False)
    tls_key: str = field(repr=False)
    peers: tuple[OpenVpnEnrollment, ...] = ()

    def __post_init__(self) -> None:
        """! @brief Verify server addressing and enrollment ownership.

        @param self Instance performing the operation.
        """
        self.access.validate(self.config)
        if self.config.profile.protocol is not VpnProtocol.OPENVPN:
            raise ValueError("Expected an OpenVPN profile")
        if not any(address.version == 4 for address in self.config.addresses):
            raise ValueError("OpenVPN requires an IPv4 tunnel subnet")
        validate_server_peers(self.config, tuple(entry.peer for entry in self.peers))
        if len({entry.identity for entry in self.peers}) != len(self.peers):
            raise ValueError("Duplicate OpenVPN certificate identity")

    def encode(self) -> dict[str, Any]:
        """! @brief Encode private server configuration and enrollment state.

        @param self Instance performing the operation.
        @return Serializable private server state.
        """
        config = self.config
        return {
            "protocol": "openvpn",
            "name": config.profile.name,
            "interface": config.profile.interface,
            "port": config.listen_port,
            "addresses": list(map(str, config.addresses)),
            "allow_lan": config.allow_lan,
            "allow_peer_forwarding": config.allow_peer_forwarding,
            "ingress": self.access.ingress,
            "uplink": self.access.uplink,
            "lan": self.access.lan,
            "networks": list(map(str, self.access.lan_networks)),
            "masquerade": self.access.masquerade,
            "authority": [self.authority.pem, self.authority.key],
            "server": [self.server.pem, self.server.key],
            "tls_key": self.tls_key,
            "peers": [
                {
                    "name": item.peer.name,
                    "addresses": list(map(str, item.peer.addresses)),
                    "identity": item.identity,
                    "certificate": (
                        [item.certificate.pem, item.certificate.key] if item.certificate else None
                    ),
                }
                for item in self.peers
            ],
        }


def decode_openvpn_state(path: Path, data: dict[str, Any]) -> OpenVpnState:
    """! @brief Restore typed desired state from a private registry.

    @param path Path associated with the stored configuration.
    @param data Decoded persistent state.
    @return Validated OpenVPN server state.
    """
    if data["protocol"] != "openvpn":
        raise ValueError("Expected OpenVPN server state")
    profile = VpnProfileConfig(
        data["name"], data["interface"], VpnProtocol.OPENVPN, VpnRole.SERVER, path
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
        tuple(map(ip_network, data["networks"])),
        data["masquerade"],
    )
    peers = tuple(
        OpenVpnEnrollment(
            VpnServerPeer(item["name"], tuple(map(ip_address, item["addresses"]))),
            item["identity"],
            Certificate(*item["certificate"]) if item["certificate"] else None,
        )
        for item in data["peers"]
    )
    return OpenVpnState(
        config,
        access,
        Certificate(*data["authority"]),
        Certificate(*data["server"]),
        data["tls_key"],
        peers,
    )
