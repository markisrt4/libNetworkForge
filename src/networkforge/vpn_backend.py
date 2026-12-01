"""! @brief Public backend for a single protected WireGuard client."""

from .profile_lifecycle import LifecycleError, ProfileLifecycle
from .vpn_client_plan import ClientPlan
from .vpn_client_runtime import ClientRuntime
from .vpn_config import VpnProfileConfig
from .vpn_if import VpnIf, VpnState, VpnStatus
from .vpn_service import initialize
from .vpn_service_lock import service_lock


class ProtectedClientBackend(VpnIf):
    """! @brief Expose a bound client without bypassing protection orchestration."""

    def __init__(
        self, lifecycle: ProfileLifecycle, runtime: ClientRuntime, plan: ClientPlan
    ) -> None:
        self._lifecycle = lifecycle
        self._runtime = runtime
        self._plan = plan

    def _require_bound(self, config: VpnProfileConfig) -> None:
        if config != self._runtime.tunnel.config:
            raise LifecycleError("VPN configuration does not match bound client")

    def install(self, config: VpnProfileConfig) -> None:
        """! @brief Install the bound inactive tunnel profile."""
        self._require_bound(config)
        with service_lock():
            self._lifecycle.install(config)

    def start(self, config: VpnProfileConfig) -> None:
        """! @brief Initialize or recover protected activation."""
        self._require_bound(config)
        with service_lock():
            initialize(self._runtime, self._plan)

    def stop(self, config: VpnProfileConfig) -> None:
        """! @brief Reconcile to protected inactive state."""
        self._require_bound(config)
        with service_lock():
            self._runtime.coordinator.recover(self._plan, self._runtime.owner)

    def remove(self, config: VpnProfileConfig) -> None:
        """! @brief Remove an inactive tunnel profile while retaining protective guards."""
        self._require_bound(config)
        with service_lock():
            status = self._runtime.status(self._plan)
            if status.state is not VpnState.INACTIVE or not status.traffic_protected:
                raise LifecycleError("Removal requires verified protected inactive state")
            self._runtime.coordinator.recover(self._plan, self._runtime.owner)
            self._lifecycle.remove(config)

    def get_status(self, config: VpnProfileConfig) -> VpnStatus:
        """! @brief Inspect the bound client without changing host state."""
        self._require_bound(config)
        return self._runtime.status(self._plan)
