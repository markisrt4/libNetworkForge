"""! @brief Router subsystem orchestration."""

from __future__ import annotations

from pathlib import Path

from .interface_probe import InterfaceProbe
from .network_manager_router import NetworkManagerRouter
from .router_config import RouterConfig
from .router_if import RouterIf
from .router_status import RouterStatus


class RouterManagerError(RuntimeError):
    """! @brief Raised when router orchestration fails."""


class RouterManager:
    """! @brief Coordinates router configuration, validation, and runtime control."""

    def __init__(
        self,
        config: RouterConfig,
        *,
        interface_probe: InterfaceProbe | None = None,
        router: RouterIf | None = None,
    ) -> None:
        """! @brief Bind router settings, interface discovery, and the runtime backend.

        @param self RouterManager instance.
        @param config Validated router configuration.
        @param interface_probe Optional Linux interface discovery implementation.
        @param router Optional router control backend.
        """
        self._config = config
        self._interface_probe = interface_probe or InterfaceProbe()
        self._router = router or self._create_router(config)

    @classmethod
    def from_file(
        cls,
        path: str | Path,
        *,
        interface_probe: InterfaceProbe | None = None,
        router: RouterIf | None = None,
    ) -> RouterManager:
        """! @brief Create a manager from a TOML configuration file.

        @param cls RouterManager class used to construct the result.
        @param path Path to the router TOML file.
        @param interface_probe Optional Linux interface discovery implementation.
        @param router Optional router control backend.
        @return Router manager configured from TOML.
        """

        return cls(
            RouterConfig.load(path),
            interface_probe=interface_probe,
            router=router,
        )

    @property
    def config(self) -> RouterConfig:
        """! @brief Return the active router configuration.

        @param self RouterManager instance.
        @return Configuration retained by the manager.
        """

        return self._config

    @property
    def router(self) -> RouterIf:
        """! @brief Return the managed router implementation.

        @param self RouterManager instance.
        @return Backend implementing router lifecycle operations.
        """

        return self._router

    def validate(self) -> None:
        """! @brief Validate configured interfaces and required files.

        @param self RouterManager instance.
        @exception RouterManagerError If the configured interfaces or files fail validation.
        """

        wifi_config = self._config.lan_wifi
        wan_config = self._config.wan

        if wifi_config.enabled:
            if wifi_config.interface == wan_config.interface:
                raise RouterManagerError("WAN and Wi-Fi LAN interfaces cannot be the same")

            interfaces = {
                interface.name: interface for interface in self._interface_probe.discover()
            }

            wifi_interface = interfaces.get(wifi_config.interface)

            if wifi_interface is None:
                raise RouterManagerError(
                    f"Configured Wi-Fi LAN interface was not found: {wifi_config.interface}"
                )

            if not wifi_interface.capabilities.access_point:
                raise RouterManagerError(
                    f"Configured Wi-Fi interface does not support AP mode: {wifi_config.interface}"
                )

            if wifi_config.driver is not None and wifi_interface.driver != wifi_config.driver:
                raise RouterManagerError(
                    "Configured Wi-Fi driver does not match detected driver: "
                    f"expected {wifi_config.driver}, "
                    f"detected {wifi_interface.driver or '-'}"
                )

            if wifi_config.usb_id is not None and wifi_interface.usb_id != wifi_config.usb_id:
                raise RouterManagerError(
                    "Configured Wi-Fi USB ID does not match detected device: "
                    f"expected {wifi_config.usb_id}, "
                    f"detected {wifi_interface.usb_id or '-'}"
                )

            if not wifi_config.password_file.is_file():
                raise RouterManagerError(
                    f"Wi-Fi password file does not exist: {wifi_config.password_file}"
                )

        if self._config.lan_ethernet.enabled:
            lan_interface = self._config.lan_ethernet.interface

            if not lan_interface:
                raise RouterManagerError("Wired LAN is enabled but no interface is configured")

            if lan_interface == wan_config.interface:
                raise RouterManagerError("WAN and wired LAN interfaces cannot be the same")

    def start(self) -> RouterStatus:
        """! @brief Validate and start the configured router.

        @param self RouterManager instance.
        @return Status read from the backend after startup.
        """

        self.validate()
        self._router.start_router()
        return self._router.get_status()

    def stop(self) -> RouterStatus:
        """! @brief Stop the configured router.

        @param self RouterManager instance.
        @return Status read from the backend after shutdown.
        """

        self._router.stop_router()
        return self._router.get_status()

    def restart(self) -> RouterStatus:
        """! @brief Validate and restart the configured router.

        @param self RouterManager instance.
        @return Status read from the backend after restart.
        """

        self.validate()
        self._router.restart_router()
        return self._router.get_status()

    def get_status(self) -> RouterStatus:
        """! @brief Return the current router status.

        @param self RouterManager instance.
        @return Current status reported by the backend.
        """

        return self._router.get_status()

    @staticmethod
    def _create_router(config: RouterConfig) -> RouterIf:
        if config.wan.connection_type != "ethernet":
            raise RouterManagerError(
                f"Unsupported WAN connection type: {config.wan.connection_type}"
            )

        if not config.lan_wifi.enabled:
            raise RouterManagerError("NetworkManagerRouter currently requires Wi-Fi LAN")

        return NetworkManagerRouter(
            connection_name=config.router.name,
            wan_interface=config.wan.interface,
            lan_interface=config.lan_wifi.interface,
        )
