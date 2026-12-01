"""! @brief Common NetworkManager command and connection discovery backend."""

import subprocess
from collections.abc import Callable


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
