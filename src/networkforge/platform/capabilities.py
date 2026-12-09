"""! @brief Non-mutating host platform and executable discovery."""

import os
import shutil
import sys
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PlatformCapabilities:
    """! @brief Preliminary deployment facts, not proof of kernel permissions."""

    platform: str
    android: bool
    root: bool
    missing_tools: tuple[str, ...]

    @property
    def router_candidate(self) -> bool:
        """! @brief Indicate whether basic Linux deployment prerequisites exist.

        @param self PlatformCapabilities instance.
        @return Whether the detected platform meets the basic router prerequisites.
        """
        return (
            self.platform == "linux" and not self.android and self.root and not self.missing_tools
        )


def inspect_platform(tools: tuple[str, ...] = ("ip", "nft", "nmcli")) -> PlatformCapabilities:
    """! @brief Inspect prerequisites without invoking networking commands.

    @param tools Names of the operating-system executables to locate.
    @return Snapshot of available tools and Linux platform capabilities.
    """
    android = (
        sys.platform == "android"
        or bool(os.environ.get("TERMUX_VERSION"))
        or "/com.termux/" in os.environ.get("PREFIX", "")
    )
    geteuid = getattr(os, "geteuid", None)
    return PlatformCapabilities(
        platform=sys.platform,
        android=android,
        root=geteuid is not None and geteuid() == 0,
        missing_tools=tuple(tool for tool in tools if shutil.which(tool) is None),
    )
