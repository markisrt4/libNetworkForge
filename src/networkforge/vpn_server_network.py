"""! @brief Shared Linux server interface, route, and forwarding checks."""

import json
import socket
import subprocess
from ipaddress import ip_network
from pathlib import Path

from .nm_backend import LifecycleError
from .vpn_server_config import VpnServerConfig


def verify_free_server_network(config: VpnServerConfig) -> None:
    """! @brief Reject an existing interface or route overlapping the tunnel.

    @param config Validated configuration for the operation.
    """
    try:
        socket.if_nametoindex(config.profile.interface)
    except OSError:
        pass
    else:
        raise LifecycleError("A kernel interface already uses the server name")
    try:
        for address in config.addresses:
            output = subprocess.run(
                ["ip", f"-{address.version}", "-j", "route", "show", "table", "all"],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            ).stdout
            for route in json.loads(output):
                destination = route.get("dst", "default")
                if destination != "default" and address.network.overlaps(ip_network(destination)):
                    raise LifecycleError("Server tunnel subnet overlaps a host route")
    except (OSError, subprocess.SubprocessError, ValueError):
        raise LifecycleError("Cannot verify server subnet availability") from None


def verify_server_forwarding(config: VpnServerConfig) -> None:
    """! @brief Require host forwarding for enabled tunnel forwarding modes.

    @param config Validated configuration for the operation.
    """
    if config.allow_lan or config.allow_internet or config.allow_peer_forwarding:
        settings = {4: "ipv4/ip_forward", 6: "ipv6/conf/all/forwarding"}
        for address in config.addresses:
            if Path("/proc/sys/net", settings[address.version]).read_text().strip() != "1":
                raise LifecycleError("Required host IP forwarding is disabled")
