"""! @brief Protocol-independent VPN profile configuration."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path


class VpnProtocol(str, Enum):
    """! @brief Supported VPN protocol identifiers."""

    WIREGUARD = "wireguard"
    OPENVPN = "openvpn"


class VpnRole(str, Enum):
    """! @brief VPN endpoint role."""

    CLIENT = "client"
    SERVER = "server"


@dataclass(frozen=True, slots=True)
class VpnProfileConfig:
    """! @brief VPN profile intent, without inline credentials."""

    name: str
    interface: str
    protocol: VpnProtocol
    role: VpnRole
    config_file: Path
    kill_switch: bool = True
    dns_servers: tuple[IPv4Address | IPv6Address, ...] = ()

    def __post_init__(self) -> None:
        """! @brief Reject invalid profile identifiers and configuration paths.

        @param self Instance performing the operation.
        """
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", self.name):
            raise ValueError("Invalid VPN profile name")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}", self.interface):
            raise ValueError("Invalid VPN interface name")
        if not isinstance(self.protocol, VpnProtocol):
            raise TypeError("Invalid VPN protocol")
        if not isinstance(self.role, VpnRole):
            raise TypeError("Invalid VPN role")
        if not self.config_file.is_absolute():
            raise ValueError("VPN configuration path must be absolute")
        if not isinstance(self.kill_switch, bool):
            raise TypeError("Invalid VPN kill switch setting")
        if not all(isinstance(server, (IPv4Address, IPv6Address)) for server in self.dns_servers):
            raise ValueError("VPN DNS servers must be IP addresses")
