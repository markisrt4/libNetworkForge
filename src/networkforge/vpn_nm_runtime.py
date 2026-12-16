"""! @brief Internal NetworkManager tunnel operations for the protected coordinator."""

from dataclasses import dataclass

from .nm_backend import activate_connection, require_free_interface
from .profile_lifecycle import LifecycleError, ProfileLifecycle
from .vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from .vpn_nm_settings import verify_loaded_settings


@dataclass(slots=True)
class ManagedTunnelRuntime:
    """! @brief Bind a managed WireGuard client to coordinator-owned operations.

    Call only while holding the profile store lifecycle lock.
    """

    lifecycle: ProfileLifecycle
    config: VpnProfileConfig

    def _identifier(self) -> str:
        if self.config.protocol != VpnProtocol.WIREGUARD or self.config.role != VpnRole.CLIENT:
            raise LifecycleError("Only managed WireGuard clients are supported")
        return self.lifecycle._verify_owned(self.config)

    def start(self) -> None:
        """! @brief Activate only the owned UUID on its configured interface.

        @param self Instance performing the operation.
        """
        identifier = self._identifier()
        active = self.lifecycle._active_devices()
        require_free_interface(
            active, identifier, self.config.interface, error="VPN interface is occupied"
        )
        if identifier in active:
            raise LifecycleError("Recover active VPN before starting a verified connection")
        self.lifecycle._run(["connection", "load", str(self.lifecycle.store.path_for(self.config))])
        if self._identifier() != identifier or identifier in self.lifecycle._active_devices():
            raise LifecycleError("VPN identity or activation changed during reload")
        verify_loaded_settings(self.lifecycle._run, identifier, self.config.interface)
        activate_connection(self.lifecycle._run, identifier)
        self.verify()

    def verify(self) -> None:
        """! @brief Verify managed connection identity and active interface.

        @param self Instance performing the operation.
        """
        identifier = self._identifier()
        verify_loaded_settings(self.lifecycle._run, identifier, self.config.interface)
        self.lifecycle._verify_runtime(self.config, identifier)

    def is_active(self) -> bool:
        """! @brief Inspect the owned connection without changing runtime state.

        @param self Instance performing the operation.
        @return Whether the owned tunnel is active.
        """
        identifier = self._identifier()
        if identifier not in self.lifecycle._uuids(active=True):
            return False
        self.verify()
        return True

    def stop(self) -> None:
        """! @brief Stop only the owned UUID and confirm deactivation.

        @param self Instance performing the operation.
        """
        identifier = self._identifier()
        self.lifecycle.deactivate(identifier, error="Managed VPN remains active")
