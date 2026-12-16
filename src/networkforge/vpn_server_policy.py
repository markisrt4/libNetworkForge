"""! @brief Protocol-independent policy for a dedicated VPN server interface."""

from dataclasses import dataclass
from ipaddress import IPv4Network, IPv6Network

from .firewall_rules import validate_interface
from .vpn_server_config import VpnServerConfig


@dataclass(frozen=True, slots=True)
class ServerAccess:
    """! @brief Select the ingress, internet uplink and explicitly routed LAN prefixes."""

    ingress: str
    uplink: str | None = None
    lan: str | None = None
    lan_networks: tuple[IPv4Network | IPv6Network, ...] = ()
    masquerade: bool = False

    def validate(self, server: VpnServerConfig) -> None:
        """! @brief Reject contradictory policies and overlapping tunnel prefixes.

        @param self Instance performing the operation.
        @param server Validated server configuration.
        """
        if not isinstance(self.masquerade, bool):
            raise TypeError("Masquerade permission must be boolean")
        validate_interface(self.ingress)
        for interface in (self.ingress, self.uplink, self.lan):
            if interface is not None:
                validate_interface(interface)
                if interface == server.profile.interface:
                    raise ValueError("External interface matches server tunnel")
        if server.allow_lan and (not self.lan or not self.lan_networks):
            raise ValueError("LAN access requires an interface and explicit prefixes")
        if server.allow_internet != (self.uplink is not None):
            raise ValueError("Internet forwarding requires an explicit uplink")
        if self.masquerade and not server.allow_internet:
            raise ValueError("Masquerade requires internet forwarding")
        for network in self.lan_networks:
            if network.prefixlen == 0 or any(
                network.version == address.version and network.overlaps(address.network)
                for address in server.addresses
            ):
                raise ValueError("Invalid LAN prefix")
