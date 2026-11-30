"""! @brief Coordinate DHCP configuration with managed hotspot activation."""

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from .vpn_client_plan import ClientPlan
from .vpn_dhcp_store import DhcpDnsStore
from .vpn_provisioning import VpnProvisioningError


@dataclass(slots=True)
class DhcpRuntime:
    """! @brief Stage DHCP only while the managed hotspot is inactive."""

    store: DhcpDnsStore
    is_active: Callable[[], bool]
    start_hotspot: Callable[[], None]
    stop_hotspot: Callable[[], None]

    def prepare(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Install and verify DNS configuration before hotspot startup."""
        if self.is_active():
            raise VpnProvisioningError("Stop hotspot before staging VPN DHCP")
        self.store.install(plan, owner)
        self.store.verify(plan, owner)

    def activate(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Start hotspot after caller establishes forwarding protection."""
        self.store.verify(plan, owner)
        if not self.is_active():
            self.start_hotspot()
        if not self.is_active():
            raise VpnProvisioningError("Managed hotspot did not activate")
        self.store.verify(plan, owner)

    def stop(self) -> None:
        """! @brief Stop hotspot without removing DHCP configuration."""
        if self.is_active():
            self.stop_hotspot()
        if self.is_active():
            raise VpnProvisioningError("Managed hotspot remains active")
