"""Coordinate managed keyfiles with NetworkManager."""

import subprocess
from collections.abc import Callable
from dataclasses import replace
from functools import wraps
from pathlib import Path
from typing import Concatenate, ParamSpec, TypeVar

from .nm_backend import (
    LifecycleError,
    NetworkManagerBackend,
    activate_connection,
    require_active_interface,
    require_free_interface,
    require_owned_profile,
    run_nmcli,
)
from .profile_store import ProfileStore
from .provisioning import profile_uuid
from .router_config import RouterConfig
from .vpn_config import VpnProfileConfig
from .vpn_provisioning import vpn_profile_uuid

__all__ = ["LifecycleError", "ProfileLifecycle", "run_nmcli"]

P = ParamSpec("P")
T = TypeVar("T")


def _serialized(
    method: Callable[Concatenate["ProfileLifecycle", P], T],
) -> Callable[Concatenate["ProfileLifecycle", P], T]:
    @wraps(method)
    def wrapped(self: "ProfileLifecycle", /, *args: P.args, **kwargs: P.kwargs) -> T:
        with self._lock():
            return method(self, *args, **kwargs)

    return wrapped


class ProfileLifecycle(NetworkManagerBackend):
    """Load and remove managed profiles without activating them."""

    def __init__(
        self,
        store: ProfileStore,
        runner: Callable[[list[str]], str] = run_nmcli,
    ) -> None:
        self.store = store
        super().__init__(runner)
        self._lock = store.lifecycle_lock

    @_serialized
    def install(self, config: RouterConfig | VpnProfileConfig) -> Path:
        """Install and load a profile, leaving activation explicit."""
        identifier = (
            vpn_profile_uuid(config)
            if isinstance(config, VpnProfileConfig)
            else profile_uuid(config)
        )
        if identifier in self._uuids(active=True):
            raise LifecycleError("Managed connection is active")
        path = self.store.path_for(config)
        loaded = identifier in self._uuids()
        if loaded:
            # Verify the loaded connection points at our exact managed keyfile.
            filenames = self._filenames(identifier)
            if filenames != [str(path)] or not path.is_file():
                raise LifecycleError("Connection UUID already loaded from another profile")
            return self.store.install(config)
        existed = path.exists()
        path = self.store.install(config)
        try:
            self._run(["connection", "load", str(path)])
            if identifier not in self._uuids():
                raise LifecycleError("Managed connection was not loaded")
        except (LifecycleError, OSError, subprocess.SubprocessError):
            # Only undo a new file if NetworkManager confirms it is not loaded.
            # If state cannot be determined, preserve the file for recovery.
            if not existed and identifier not in self._uuids():
                self.store.remove(config)
            raise
        return path

    @_serialized
    def remove(self, config: RouterConfig | VpnProfileConfig) -> bool:
        """Remove an inactive profile and refresh NetworkManager."""
        identifier = (
            vpn_profile_uuid(config)
            if isinstance(config, VpnProfileConfig)
            else profile_uuid(config)
        )
        if identifier in self._uuids(active=True):
            raise LifecycleError("Stop the managed connection before removal")
        removed = self.store.remove(config)
        if removed:
            self._run(["connection", "reload"])
            if identifier in self._uuids():
                raise LifecycleError("Connection remains loaded after removal")
        return removed

    def _verify_owned(self, config: RouterConfig | VpnProfileConfig) -> str:
        identifier = (
            vpn_profile_uuid(config)
            if isinstance(config, VpnProfileConfig)
            else profile_uuid(config)
        )
        path = self.store.path_for(config)
        filenames = self._filenames(identifier)
        require_owned_profile(filenames, path, self.store._existing)
        return identifier

    def _verify_runtime(self, config: RouterConfig | VpnProfileConfig, identifier: str) -> None:
        interface = (
            config.interface if isinstance(config, VpnProfileConfig) else config.lan_wifi.interface
        )
        require_active_interface(
            self._active_devices(),
            identifier,
            interface,
            error="Managed connection is not active on the LAN interface",
        )
        if isinstance(config, VpnProfileConfig):
            return
        addresses = self._run(["-g", "IP4.ADDRESS", "device", "show", interface]).splitlines()
        if str(config.lan_wifi.address) not in addresses:
            raise LifecycleError("Configured LAN IPv4 address is missing")

    @_serialized
    def start(self, config: RouterConfig | VpnProfileConfig) -> None:
        """Activate the managed profile and verify its active UUID."""
        identifier = self._verify_owned(config)
        active = self._active_devices()
        if isinstance(config, VpnProfileConfig):
            raise LifecycleError("VPN activation requires verified routing and firewall policy")
        if config.vpn.enabled or config.vpn.kill_switch:
            raise LifecycleError("Protected hotspot requires VPN coordinator activation")
        protected = replace(config, vpn=replace(config.vpn, enabled=True, kill_switch=True))
        if self.store.path_for(protected).exists():
            raise LifecycleError("Protected hotspot installed; ordinary activation refused")
        interface = config.lan_wifi.interface
        require_free_interface(
            active, identifier, interface, error="LAN interface is occupied by another connection"
        )
        if identifier in active:
            self._verify_runtime(config, identifier)
            return
        try:
            activate_connection(self._run, identifier, interface=interface)
            self._verify_runtime(config, identifier)
        except (LifecycleError, OSError, subprocess.SubprocessError):
            if identifier in self._uuids(active=True):
                self._run(["connection", "down", "uuid", identifier])
                if identifier in self._uuids(active=True):
                    raise LifecycleError("Activation rollback did not complete") from None
            raise

    @_serialized
    def stop(self, config: RouterConfig | VpnProfileConfig) -> None:
        """Deactivate only the managed connection."""
        identifier = self._verify_owned(config)
        if identifier in self._uuids(active=True):
            self._run(["connection", "down", "uuid", identifier])
            if identifier in self._uuids(active=True):
                raise LifecycleError("Managed connection remains active")
