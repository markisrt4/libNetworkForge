"""! @brief Router runtime status models."""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Interface, IPv6Interface

IpInterface = IPv4Interface | IPv6Interface


@dataclass(frozen=True, slots=True)
class RouterStatus:
    """! @brief Describes the current runtime state of a router connection."""

    running: bool
    connection_name: str
    wan_interface: str
    lan_interface: str
    ssid: str | None = None
    internet_connected: bool = False
    addresses: tuple[IpInterface, ...] = field(default_factory=tuple)

    @property
    def state_text(self) -> str:
        """! @brief Return a user-friendly router state string.

        @param self RouterStatus instance.
        @return Display label for the observed router state.
        """

        return "running" if self.running else "stopped"
