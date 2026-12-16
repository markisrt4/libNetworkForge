"""! @brief Strict WireGuard configuration parsing without command execution."""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass, field
from ipaddress import (
    IPv4Interface,
    IPv4Network,
    IPv6Address,
    IPv6Interface,
    IPv6Network,
    ip_interface,
    ip_network,
)

from .vpn_provisioning import VpnProvisioningError


@dataclass(frozen=True, slots=True)
class WireGuardPeer:
    """! @brief Validated peer settings."""

    public_key: str
    allowed_ips: tuple[IPv4Network | IPv6Network, ...]
    preshared_key: str | None = field(default=None, repr=False)
    endpoint: str | None = None
    keepalive: int = 0


@dataclass(frozen=True, slots=True)
class WireGuardConfig:
    """! @brief Validated tunnel settings."""

    private_key: str = field(repr=False)
    addresses: tuple[IPv4Interface | IPv6Interface, ...]
    peers: tuple[WireGuardPeer, ...]
    listen_port: int = 0


def _key(value: str) -> str:
    try:
        decoded = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise VpnProvisioningError("Invalid WireGuard key") from None
    if len(decoded) != 32 or base64.b64encode(decoded).decode("ascii") != value:
        raise VpnProvisioningError("Invalid WireGuard key")
    return value


def _number(value: str, maximum: int) -> int:
    if not value.isascii() or not value.isdecimal() or len(value) > 5:
        raise VpnProvisioningError("Invalid WireGuard numeric setting")
    number = int(value)
    if number > maximum:
        raise VpnProvisioningError("WireGuard numeric setting out of range")
    return number


def _peer(values: dict[str, str]) -> WireGuardPeer:
    if "PublicKey" not in values or "AllowedIPs" not in values:
        raise VpnProvisioningError("WireGuard peer requires PublicKey and AllowedIPs")
    try:
        networks = tuple(ip_network(item.strip()) for item in values["AllowedIPs"].split(","))
    except ValueError:
        raise VpnProvisioningError("Invalid WireGuard allowed network") from None
    endpoint = values.get("Endpoint")
    if endpoint is not None:
        host, separator, port = endpoint.rpartition(":")
        if not separator or not host or not _number(port, 65535):
            raise VpnProvisioningError("Invalid WireGuard endpoint")
        if host.startswith("[") and host.endswith("]"):
            try:
                IPv6Address(host[1:-1])
            except ValueError:
                raise VpnProvisioningError("Invalid WireGuard endpoint") from None
        elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host):
            raise VpnProvisioningError("Invalid WireGuard endpoint")
    return WireGuardPeer(
        public_key=_key(values["PublicKey"]),
        allowed_ips=networks,
        preshared_key=_key(values["PresharedKey"]) if "PresharedKey" in values else None,
        endpoint=endpoint,
        keepalive=_number(values.get("PersistentKeepalive", "0"), 65535),
    )


def parse_wireguard(content: str) -> WireGuardConfig:
    """! @brief Parse supported WireGuard settings and reject unknown directives.
    @param content Private configuration text; never logged.
    @return Validated tunnel configuration.
    """
    interface: dict[str, str] = {}
    peers: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    allowed: set[str] = set()
    seen_interface = False
    for raw in content.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line == "[Interface]" and not seen_interface and not peers:
            seen_interface = True
            current = interface
            allowed = {"PrivateKey", "Address", "ListenPort"}
            continue
        if line == "[Peer]" and seen_interface:
            current = {}
            peers.append(current)
            allowed = {"PublicKey", "PresharedKey", "AllowedIPs", "Endpoint", "PersistentKeepalive"}
            continue
        key, separator, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if current is None or not separator or key not in allowed or key in current or not value:
            raise VpnProvisioningError("Unsupported, duplicate or invalid WireGuard directive")
        current[key] = value
    if not seen_interface or "PrivateKey" not in interface or "Address" not in interface:
        raise VpnProvisioningError("WireGuard interface requires PrivateKey and Address")
    try:
        addresses = tuple(ip_interface(item.strip()) for item in interface["Address"].split(","))
    except ValueError:
        raise VpnProvisioningError("Invalid WireGuard interface address") from None
    parsed_peers = tuple(_peer(peer) for peer in peers)
    if len({peer.public_key for peer in parsed_peers}) != len(parsed_peers):
        raise VpnProvisioningError("Duplicate WireGuard peer")
    return WireGuardConfig(
        private_key=_key(interface["PrivateKey"]),
        addresses=addresses,
        peers=parsed_peers,
        listen_port=_number(interface.get("ListenPort", "0"), 65535),
    )
