"""! @brief Shared VPN server peer identity and address validation."""

import re
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address

from .vpn_server_config import VpnServerConfig


@dataclass(frozen=True, slots=True)
class VpnServerPeer:
    """! @brief Named peer with explicitly assigned tunnel addresses."""

    name: str
    addresses: tuple[IPv4Address | IPv6Address, ...]

    def __post_init__(self) -> None:
        """! @brief Validate peer identity and address types.

        @param self Instance performing the operation.
        """
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", self.name):
            raise ValueError("Invalid VPN peer name")
        if not self.addresses:
            raise ValueError("VPN peer requires tunnel addresses")
        if not all(isinstance(address, (IPv4Address, IPv6Address)) for address in self.addresses):
            raise TypeError("Invalid VPN peer address")
        if len({address.version for address in self.addresses}) != len(self.addresses):
            raise ValueError("Only one peer address per family is supported")


def validate_server_peers(server: VpnServerConfig, peers: tuple[VpnServerPeer, ...]) -> None:
    """! @brief Reject duplicate identities, collisions and out-of-subnet addresses.

    @param server Validated server configuration.
    @param peers Existing peer allocations.
    """
    names: set[str] = set()
    assigned: set[IPv4Address | IPv6Address] = set()
    for peer in peers:
        if peer.name in names:
            raise ValueError("Duplicate VPN peer name")
        names.add(peer.name)
        for address in peer.addresses:
            if address in assigned:
                raise ValueError("Duplicate VPN peer address")
            if not any(
                address.version == interface.version
                and address in interface.network
                and address != interface.ip
                and address != interface.network.network_address
                and not (address.version == 4 and address == interface.network.broadcast_address)
                for interface in server.addresses
            ):
                raise ValueError("VPN peer address is not usable in server subnet")
            assigned.add(address)
