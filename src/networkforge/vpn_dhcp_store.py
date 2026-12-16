"""! @brief Adapt protected VPN DNS policy to common DHCP storage."""

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from .dhcp_config import DhcpConfigError
from .dhcp_store import DhcpFragmentStore
from .vpn_client_plan import ClientPlan
from .vpn_dhcp import render_dhcp_dns
from .vpn_provisioning import VpnProvisioningError


@dataclass(frozen=True, slots=True)
class DhcpDnsStore:
    """! @brief Preserve the VPN fragment identity and policy checks."""

    directory: Path
    dedicated_host: bool = False

    def _store(self) -> DhcpFragmentStore:
        return DhcpFragmentStore(self.directory, self.dedicated_host, "networkforge-vpn.conf")

    def install(self, plan: ClientPlan, owner: UUID) -> Path:
        """! @brief Install protected DNS configuration.

        @param self Instance performing the operation.
        @param plan Verified tunnel protection and routing plan.
        @param owner Identifier of the profile that owns the rules.
        @return Path to the installed DHCP configuration.
        """
        try:
            return self._store().install(render_dhcp_dns(plan), owner)
        except DhcpConfigError as exc:
            raise VpnProvisioningError(str(exc)) from exc

    def verify(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Verify protected DNS configuration.

        @param self Instance performing the operation.
        @param plan Verified tunnel protection and routing plan.
        @param owner Identifier of the profile that owns the rules.
        """
        try:
            self._store().verify(render_dhcp_dns(plan), owner)
        except DhcpConfigError as exc:
            raise VpnProvisioningError(str(exc)) from exc

    def remove(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Remove verified protected DNS configuration.

        @param self Instance performing the operation.
        @param plan Verified tunnel protection and routing plan.
        @param owner Identifier of the profile that owns the rules.
        """
        try:
            self._store().remove(render_dhcp_dns(plan), owner)
        except DhcpConfigError as exc:
            raise VpnProvisioningError(str(exc)) from exc
