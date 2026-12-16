"""! @brief Compose managed client operations and inspect protection state."""

import subprocess
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from .nft_forward_guard import FirewallError, OwnedForwardGuard
from .profile_lifecycle import LifecycleError, ProfileLifecycle
from .provisioning import ProvisioningError
from .vpn_binding import verify_client_plan
from .vpn_client_lifecycle import ClientLifecycle
from .vpn_client_plan import ClientPlan
from .vpn_config import VpnProfileConfig
from .vpn_dhcp_runtime import DhcpRuntime
from .vpn_if import VpnState, VpnStatus
from .vpn_nm_runtime import ManagedTunnelRuntime
from .vpn_provisioning import VpnProvisioningError, vpn_profile_uuid
from .vpn_route_executor import RouteExecutionError, RouteExecutor


class ClientTunnel(Protocol):
    """! @brief Operations required by the protected client coordinator."""

    @property
    def config(self) -> VpnProfileConfig:
        """! @brief Bound client configuration.

        @param self Instance performing the operation.
        @return Configuration bound to the tunnel.
        """
        ...

    def is_active(self) -> bool:
        """! @brief Determine whether the owned tunnel is active.

        @param self Instance performing the operation.
        @return Whether the owned tunnel is active.
        """
        ...


@dataclass(slots=True)
class ClientRuntime:
    """! @brief Internal composition of a managed client and its protection."""

    coordinator: ClientLifecycle
    tunnel: ClientTunnel
    owner: UUID

    def status(self, plan: ClientPlan) -> VpnStatus:
        """! @brief Inspect connection and protection without changing the host.

        @param self Instance performing the operation.
        @param plan Verified tunnel protection and routing plan.
        @return Observed client state and forwarding protection.
        """
        with self.coordinator.lock():
            try:
                active = self.tunnel.is_active()
            except (LifecycleError, ProvisioningError, OSError, subprocess.SubprocessError):
                return VpnStatus(VpnState.UNKNOWN)
            state = VpnState.ACTIVE if active else VpnState.INACTIVE
            try:
                self.coordinator._verify_plan(plan)
                if not plan.firewall.protect_dns:
                    return VpnStatus(state)
                if self.coordinator.dhcp is not None:
                    self.coordinator.dhcp.store.verify(plan, self.owner)
                    if self.coordinator.dhcp.is_active() != active:
                        return VpnStatus(state)
                self.coordinator.firewall.verify(plan.firewall, self.owner)
                self.coordinator.routing.verify(
                    plan.firewall, plan.routes, plan.table, plan.priority, active=active
                )
            except (
                FirewallError,
                LifecycleError,
                RouteExecutionError,
                ProvisioningError,
                VpnProvisioningError,
                OSError,
                subprocess.SubprocessError,
            ):
                return VpnStatus(state)
            return VpnStatus(state, traffic_protected=True)


def compose_client(
    lifecycle: ProfileLifecycle,
    config: VpnProfileConfig,
    firewall: OwnedForwardGuard,
    routing: RouteExecutor,
    dhcp: DhcpRuntime | None = None,
) -> ClientRuntime:
    """! @brief Bind the coordinator to the existing persistent profile lock.

    @param lifecycle NetworkManager profile lifecycle coordinator.
    @param config Validated configuration for the operation.
    @param firewall Managed tunnel forwarding guard.
    @param routing Executor for the isolated routing policy.
    @param dhcp Managed DHCP and DNS runtime.
    @return WireGuard client bound to the protection coordinator.
    """
    tunnel = ManagedTunnelRuntime(lifecycle, config)
    coordinator = ClientLifecycle(
        firewall,
        routing,
        lifecycle.store.lifecycle_lock,
        tunnel.start,
        tunnel.stop,
        tunnel.verify,
        lambda plan: verify_client_plan(lifecycle.store, config, plan),
        dhcp,
    )
    return ClientRuntime(coordinator, tunnel, UUID(vpn_profile_uuid(config)))
