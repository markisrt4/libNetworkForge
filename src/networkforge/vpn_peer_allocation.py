"""! @brief Allocate unused addresses within configured VPN server subnets."""

from ipaddress import IPv4Address, IPv6Address

from .vpn_server_config import VpnServerConfig
from .vpn_server_peer import VpnServerPeer, validate_server_peers


def allocate_peer(
    server: VpnServerConfig, peers: tuple[VpnServerPeer, ...], name: str
) -> VpnServerPeer:
    """! @brief Allocate the first available host address in each configured family.

    @param server Validated server configuration.
    @param peers Existing peer allocations.
    @param name Persistent peer name.
    @return Peer identity with an available address in each family.
    """
    validate_server_peers(server, peers)
    if any(peer.name == name for peer in peers):
        raise ValueError("Duplicate VPN peer name")
    occupied = {address for peer in peers for address in peer.addresses}
    addresses: list[IPv4Address | IPv6Address] = []
    for interface in server.addresses:
        address = next(
            (
                host
                for host in interface.network.hosts()
                if host != interface.ip and host not in occupied
            ),
            None,
        )
        if address is None:
            raise ValueError("VPN server address pool exhausted")
        addresses.append(address)
    peer = VpnServerPeer(name, tuple(addresses))
    validate_server_peers(server, (*peers, peer))
    return peer
