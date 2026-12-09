"""! @brief Common NetworkManager command and connection discovery backend."""

import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path


class LifecycleError(RuntimeError):
    """! @brief NetworkManager could not safely complete an operation."""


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


class NetworkManagerBackend:
    """! @brief Query NetworkManager independently of profile policy."""

    def __init__(self, runner: Callable[[list[str]], str] = run_nmcli) -> None:
        self._run = runner

    def _uuids(self, *, active: bool = False) -> set[str]:
        arguments = ["-t", "-f", "UUID", "connection", "show"]
        if active:
            arguments.append("--active")
        return set(self._run(arguments).splitlines())

    def _filenames(self, identifier: str) -> list[str]:
        output = self._run(["-t", "--escape", "no", "-f", "UUID,FILENAME", "connection", "show"])
        return [
            filename
            for line in output.splitlines()
            for uuid, separator, filename in [line.partition(":")]
            if separator and uuid == identifier
        ]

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

    def deactivate(self, identifier: str, *, error: str) -> None:
        """! @brief Deactivate a previously verified owned UUID and confirm release."""
        if identifier in self._uuids(active=True):
            self._run(["connection", "down", "uuid", identifier])
        if identifier in self._uuids(active=True):
            raise LifecycleError(error)

    def load_profile(
        self, identifier: str, path: Path, *, existed: bool, remove: Callable[[], bool]
    ) -> None:
        """! @brief Load a keyfile and roll back a new file only if confirmed unloaded."""
        try:
            self._run(["connection", "load", str(path)])
            if identifier not in self._uuids():
                raise LifecycleError("Managed connection was not loaded")
        except (LifecycleError, OSError, subprocess.SubprocessError):
            if not existed and identifier not in self._uuids():
                remove()
            raise

    def reload_removed_profile(self, identifier: str) -> None:
        """! @brief Refresh NetworkManager and confirm a removed UUID is absent."""
        self._run(["connection", "reload"])
        if identifier in self._uuids():
            raise LifecycleError("Connection remains loaded after removal")

    def activate_verified(
        self, identifier: str, interface: str | None, verify: Callable[[], None]
    ) -> None:
        """! @brief Activate an inactive connection and roll back failed verification."""
        try:
            activate_connection(self._run, identifier, interface=interface)
            verify()
        except (LifecycleError, OSError, subprocess.SubprocessError):
            if identifier in self._uuids(active=True):
                self._run(["connection", "down", "uuid", identifier])
                if identifier in self._uuids(active=True):
                    raise LifecycleError("Activation rollback did not complete") from None
            raise


def require_owned_profile(
    filenames: list[str], path: Path, read_owned: Callable[[Path], str | None]
) -> None:
    """! @brief Require a unique loaded filename and an owned keyfile."""
    if filenames != [str(path)] or read_owned(path) is None:
        raise LifecycleError("Connection is not a managed profile")


def require_free_interface(
    active: Mapping[str, set[str]], identifier: str, interface: str, *, error: str
) -> None:
    """! @brief Reject an interface occupied by a different connection."""
    if any(interface in devices for uuid, devices in active.items() if uuid != identifier):
        raise LifecycleError(error)


def require_active_interface(
    active: Mapping[str, set[str]], identifier: str, interface: str, *, error: str
) -> None:
    """! @brief Require the connection to be active on exactly one expected interface."""
    if active.get(identifier) != {interface}:
        raise LifecycleError(error)


def activate_connection(
    runner: Callable[[list[str]], str], identifier: str, *, interface: str | None = None
) -> None:
    """! @brief Activate a previously verified connection by UUID."""
    arguments = ["connection", "up", "uuid", identifier]
    if interface is not None:
        arguments.extend(["ifname", interface])
    runner(arguments)
