"""Coordinate managed keyfiles with NetworkManager."""

import subprocess
from collections.abc import Callable
from dataclasses import replace
from functools import wraps
from pathlib import Path
from typing import Concatenate, ParamSpec, TypeVar

from .profile_store import ProfileStore
from .provisioning import profile_uuid
from .router_config import RouterConfig
from .vpn_config import VpnProfileConfig
from .vpn_provisioning import vpn_profile_uuid


class LifecycleError(RuntimeError):
    """NetworkManager could not safely complete an operation."""


def run_nmcli(arguments: list[str]) -> str:
    """Execute nmcli without logging potentially sensitive output."""
    result = subprocess.run(
        ["nmcli", "--wait", "20", *arguments],
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    if result.returncode:
        raise LifecycleError("NetworkManager command failed")
    return result.stdout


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


class ProfileLifecycle:
    """Load and remove managed profiles without activating them."""

    def __init__(
        self,
        store: ProfileStore,
        runner: Callable[[list[str]], str] = run_nmcli,
    ) -> None:
        self.store = store
        self._run = runner
        self._lock = store.lifecycle_lock

    def _uuids(self, *, active: bool = False) -> set[str]:
        arguments = ["-t", "-f", "UUID", "connection", "show"]
        if active:
            arguments.append("--active")
        return set(self._run(arguments).splitlines())

    def _filenames(self, identifier: str) -> list[str]:
        output = self._run(
            ["-t", "--escape", "no", "-f", "UUID,FILENAME", "connection", "show"]
        )
        return [
            filename
            for line in output.splitlines()
            for uuid, separator, filename in [line.partition(":")]
            if separator and uuid == identifier
        ]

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
        if filenames != [str(path)] or self.store._existing(path) is None:
            raise LifecycleError("Connection is not a managed profile")
        return identifier

    def _active_devices(self) -> dict[str, set[str]]:
        output = self._run(
            [
                "-t",
                "--escape",
                "no",
                "-f",
                "UUID,DEVICE",
                "connection",
                "show",
                "--active",
            ]
        )
        devices: dict[str, set[str]] = {}
        for line in output.splitlines():
            identifier, separator, device = line.partition(":")
            if not separator or not identifier:
                raise LifecycleError("Invalid active connection response")
            devices.setdefault(identifier, set()).update(device.split(","))
        return devices

    def _verify_runtime(self, config: RouterConfig | VpnProfileConfig, identifier: str) -> None:
        interface = (
            config.interface if isinstance(config, VpnProfileConfig) else config.lan_wifi.interface
        )
        if self._active_devices().get(identifier) != {interface}:
            raise LifecycleError("Managed connection is not active on the LAN interface")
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
        if any(interface in devices for uuid, devices in active.items() if uuid != identifier):
            raise LifecycleError("LAN interface is occupied by another connection")
        if identifier in active:
            self._verify_runtime(config, identifier)
            return
        try:
            self._run(["connection", "up", "uuid", identifier, "ifname", interface])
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
