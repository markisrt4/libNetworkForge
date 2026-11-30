"""! @brief Manage the owned hotspot under the VPN coordinator lock."""

from dataclasses import dataclass

from .profile_lifecycle import LifecycleError, ProfileLifecycle
from .router_config import RouterConfig


@dataclass(slots=True)
class ManagedHotspotRuntime:
    """! @brief Operate the managed hotspot without reacquiring the shared lock."""

    lifecycle: ProfileLifecycle
    config: RouterConfig

    def is_active(self) -> bool:
        """! @brief Verify ownership and inspect hotspot activation."""
        identifier = self.lifecycle._verify_owned(self.config)
        if identifier not in self.lifecycle._uuids(active=True):
            return False
        self.lifecycle._verify_runtime(self.config, identifier)
        return True

    def start(self) -> None:
        """! @brief Activate the owned hotspot on its configured LAN interface."""
        identifier = self.lifecycle._verify_owned(self.config)
        interface = self.config.lan_wifi.interface
        active = self.lifecycle._active_devices()
        if any(interface in devices for uuid, devices in active.items() if uuid != identifier):
            raise LifecycleError("Hotspot interface is occupied")
        if identifier not in active:
            self.lifecycle._run(
                ["connection", "up", "uuid", identifier, "ifname", interface]
            )
        self.lifecycle._verify_runtime(self.config, identifier)

    def stop(self) -> None:
        """! @brief Stop the owned hotspot even if runtime verification fails."""
        identifier = self.lifecycle._verify_owned(self.config)
        if identifier in self.lifecycle._uuids(active=True):
            self.lifecycle._run(["connection", "down", "uuid", identifier])
        if identifier in self.lifecycle._uuids(active=True):
            raise LifecycleError("Managed hotspot remains active")
