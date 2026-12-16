"""! @brief VPN compatibility adapter for common DHCP lifecycle."""

from uuid import UUID

from .dhcp_config import DhcpConfigError
from .dhcp_runtime import DhcpRuntime as CommonDhcpRuntime
from .vpn_client_plan import ClientPlan
from .vpn_provisioning import VpnProvisioningError


class DhcpRuntime(CommonDhcpRuntime[ClientPlan]):
    """! @brief Translate common DHCP failures into VPN lifecycle failures."""

    def prepare(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Prepare protected DHCP configuration.

        @param self Instance performing the operation.
        @param plan Verified tunnel protection and routing plan.
        @param owner Identifier of the profile that owns the rules.
        """
        try:
            super().prepare(plan, owner)
        except DhcpConfigError as exc:
            raise VpnProvisioningError(str(exc)) from exc

    def activate(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Activate protected DHCP configuration.

        @param self Instance performing the operation.
        @param plan Verified tunnel protection and routing plan.
        @param owner Identifier of the profile that owns the rules.
        """
        try:
            super().activate(plan, owner)
        except DhcpConfigError as exc:
            raise VpnProvisioningError(str(exc)) from exc

    def stop(self) -> None:
        """! @brief Stop protected DHCP service.

        @param self Instance performing the operation.
        """
        try:
            super().stop()
        except DhcpConfigError as exc:
            raise VpnProvisioningError(str(exc)) from exc
