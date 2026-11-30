"""! @brief Common bounded iproute2 command backend."""

import subprocess


class RouteExecutionError(RuntimeError):
    """! @brief Kernel routing operation failed or ownership is uncertain."""


def run_ip(command: tuple[str, ...]) -> str:
    """! @brief Execute an iproute2 operation with bounded runtime."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=10, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RouteExecutionError("Kernel routing operation failed") from exc
    return result.stdout
