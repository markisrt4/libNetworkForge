"""! @brief Protocol-independent VPN server configuration."""

from dataclasses import dataclass
from ipaddress import IPv4Interface, IPv6Interface

from .vpn_config import VpnProfileConfig, VpnRole


@dataclass(frozen=True, slots=True)
class VpnServerConfig:
    """! @brief Server addressing and explicitly permitted forwarding."""

    profile: VpnProfileConfig
    listen_port: int
    addresses: tuple[IPv4Interface | IPv6Interface, ...]
    allow_lan: bool = False
    allow_internet: bool = False
    allow_peer_forwarding: bool = False

    def __post_init__(self) -> None:
        """! @brief Validate server intent before provisioning.

        @param self Instance performing the operation.
        """
        if self.profile.role is not VpnRole.SERVER:
            raise ValueError("VPN server requires a server profile")
        if type(self.listen_port) is not int or not 1 <= self.listen_port <= 65535:
            raise ValueError("Invalid VPN server listen port")
        if not self.addresses:
            raise ValueError("VPN server requires tunnel addresses")
        families: set[int] = set()
        for address in self.addresses:
            if not isinstance(address, (IPv4Interface, IPv6Interface)):
                raise TypeError("Invalid VPN server tunnel address")
            if address.version in families:
                raise ValueError("Only one tunnel subnet per address family is supported")
            families.add(address.version)
            if (
                address.ip.is_unspecified
                or address.ip.is_loopback
                or address.ip.is_multicast
                or address.ip.is_link_local
                or address.network.prefixlen >= address.max_prefixlen - 1
                or address.ip == address.network.network_address
                or (
                    isinstance(address, IPv4Interface)
                    and address.ip == address.network.broadcast_address
                )
            ):
                raise ValueError("Invalid VPN server tunnel subnet or address")
        for permission in (self.allow_lan, self.allow_internet, self.allow_peer_forwarding):
            if not isinstance(permission, bool):
                raise TypeError("VPN server forwarding permissions must be boolean")
