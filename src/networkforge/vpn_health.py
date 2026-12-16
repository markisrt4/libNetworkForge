"""! @brief Inspect WireGuard handshake health."""

import subprocess
import time
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class HandshakeHealth:
    """! @brief Sanitized handshake observation."""

    age_seconds: int | None
    healthy: bool


def parse_handshake(output: str, now: int, max_age: int = 180) -> HandshakeHealth:
    """! @brief Evaluate the single peer expected by protected client mode.

    @param output Raw handshake output from WireGuard.
    @param now Current Unix timestamp in seconds.
    @param max_age Maximum accepted handshake age in seconds.
    @return Handshake age and health derived from the observation.
    """
    if max_age <= 0:
        raise ValueError("Handshake age limit must be positive")
    rows = output.splitlines()
    if len(rows) != 1:
        return HandshakeHealth(None, False)
    fields = rows[0].split()
    if len(fields) != 2:
        return HandshakeHealth(None, False)
    try:
        timestamp = int(fields[1])
    except ValueError:
        return HandshakeHealth(None, False)
    if timestamp <= 0 or timestamp > now:
        return HandshakeHealth(None, False)
    age = now - timestamp
    return HandshakeHealth(age, age <= max_age)


def inspect_handshake(interface: str, max_age: int = 180) -> HandshakeHealth:
    """! @brief Query the kernel WireGuard interface without logging raw output.

    @param interface Linux network interface name.
    @param max_age Maximum accepted handshake age in seconds.
    @return Observed WireGuard handshake age and health.
    """
    try:
        result = subprocess.run(
            ["wg", "show", interface, "latest-handshakes"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return HandshakeHealth(None, False)
    return parse_handshake(result.stdout, int(time.time()), max_age)
