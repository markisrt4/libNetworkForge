"""! @brief Secure VPN configuration file access and stable profile identity."""

from __future__ import annotations

import os
import stat
import uuid
from pathlib import Path

from .vpn_config import VpnProfileConfig, VpnProtocol, VpnRole

_MAX_CONFIG_BYTES = 256 * 1024


class VpnProvisioningError(ValueError):
    """! @brief Invalid or unsafe VPN provisioning input."""


def vpn_profile_uuid(config: VpnProfileConfig) -> str:
    """! @brief Derive a stable UUID in a separate VPN namespace.
    @param config VPN profile configuration.
    @return Managed profile UUID.
    """
    namespace = "networkforge:vpn-server:" if config.role is VpnRole.SERVER else "networkforge:vpn:"
    if config.role is VpnRole.SERVER and config.protocol is VpnProtocol.OPENVPN:
        namespace = "networkforge:openvpn-server:"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, namespace + config.name))


def read_private_config(path: Path) -> str:
    """! @brief Read a bounded private configuration without following a final symlink.
    @param path Absolute configuration file path.
    @return UTF-8 configuration content; callers must not log it.
    """
    if not path.is_absolute():
        raise VpnProvisioningError("VPN configuration path must be absolute")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or info.st_mode & 0o077
                or info.st_nlink != 1
            ):
                raise VpnProvisioningError("VPN configuration must be a private owned file")
            data = stream.read(_MAX_CONFIG_BYTES + 1)
    except OSError:
        raise VpnProvisioningError("Cannot safely open VPN configuration") from None
    if not data or len(data) > _MAX_CONFIG_BYTES or b"\x00" in data:
        raise VpnProvisioningError("Invalid VPN configuration size or content")
    try:
        return data.decode("utf-8")
    except UnicodeError:
        raise VpnProvisioningError("VPN configuration must be UTF-8") from None
