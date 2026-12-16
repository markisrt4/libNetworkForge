"""! @brief Manage the owned hotspot under the caller's lifecycle lock."""

from dataclasses import dataclass

from .nm_backend import activate_connection, require_free_interface
from .profile_lifecycle import ProfileLifecycle
from .router_config import RouterConfig


@dataclass(slots=True)
class ManagedHotspotRuntime:
    """! @brief Operate the managed hotspot without reacquiring the shared lock."""

    lifecycle: ProfileLifecycle
    config: RouterConfig

    def is_active(self) -> bool:
        """! @brief Verify ownership and inspect hotspot activation.

        @param self ManagedHotspotRuntime instance.
        @return Whether the owned hotspot is active on its configured interface.
        """
        identifier = self.lifecycle._verify_owned(self.config)
        if identifier not in self.lifecycle._uuids(active=True):
            return False
        self.lifecycle._verify_runtime(self.config, identifier)
        return True

    def start(self) -> None:
        """! @brief Activate the owned hotspot on its configured LAN interface.

        @param self ManagedHotspotRuntime instance.
        """
        identifier = self.lifecycle._verify_owned(self.config)
        interface = self.config.lan_wifi.interface
        active = self.lifecycle._active_devices()
        require_free_interface(active, identifier, interface, error="Hotspot interface is occupied")
        if identifier not in active:
            activate_connection(self.lifecycle._run, identifier, interface=interface)
        self.lifecycle._verify_runtime(self.config, identifier)

    def stop(self) -> None:
        """! @brief Stop the owned hotspot even if runtime verification fails.

        @param self ManagedHotspotRuntime instance.
        """
        identifier = self.lifecycle._verify_owned(self.config)
        self.lifecycle.deactivate(identifier, error="Managed hotspot remains active")
