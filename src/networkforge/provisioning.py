"""! @brief Build an inactive NetworkManager hotspot keyfile without exposing secrets."""

from __future__ import annotations

import os
import stat
import uuid
from pathlib import Path

from .provisioning_error import ProvisioningError
from .router_config import RouterConfig

__all__ = ["ProvisioningError", "profile_uuid", "read_password", "render_hotspot"]


def _value(value: str) -> str:
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ProvisioningError("Control characters are not supported in keyfiles")
    return value.replace("\\", "\\\\").replace(" ", "\\s")


def read_password(path: Path) -> str:
    """! @brief Read a private regular password file without following symlinks.

    @param path Path to the private passphrase file.
    @return Passphrase read from the private file.
    """
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise ProvisioningError("Password file must be a private regular file")
        password = stream.read(256).rstrip("\r\n")
    if not 8 <= len(password) <= 63 or not password.isascii():
        raise ProvisioningError("WPA2 password must contain 8 to 63 ASCII characters")
    _value(password)
    return password


def profile_uuid(config: RouterConfig) -> str:
    """! @brief Return a stable identifier for the managed connection.

    @param config Validated configuration for the operation.
    @return Deterministic identifier for the router profile.
    """
    prefix = "networkforge-vpn-hotspot:" if config.vpn.enabled else "networkforge:"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, prefix + config.router.name))


def render_hotspot(config: RouterConfig, password: str) -> str:
    """! @brief Render an inactive WPA2 shared IPv4 profile.

    @param config Validated router configuration.
    @param password Wi-Fi passphrase used to render the hotspot keyfile.
    @return NetworkManager keyfile text for the inactive IPv4 hotspot.
    """
    wifi = config.lan_wifi
    if not wifi.enabled or wifi.interface == config.wan.interface:
        raise ProvisioningError("A dedicated Wi-Fi LAN interface is required")
    if config.lan_ethernet.enabled:
        raise ProvisioningError("Wired LAN provisioning is not supported yet")
    if config.vpn.enabled != config.vpn.kill_switch:
        raise ProvisioningError("Protected hotspot requires VPN and kill switch together")
    if config.dns.mode != "automatic" or config.dns.servers:
        raise ProvisioningError("Only automatic DNS is supported")
    if wifi.security != "wpa2" or wifi.band not in {"2.4ghz", "5ghz", "auto"}:
        raise ProvisioningError("Only WPA2 on 2.4 GHz or 5 GHz is supported")
    if not 1 <= len(wifi.ssid.encode("utf-8")) <= 32:
        raise ProvisioningError("SSID must contain 1 to 32 UTF-8 bytes")
    if not 8 <= len(password) <= 63 or not password.isascii():
        raise ProvisioningError("Invalid WPA2 password")
    band = {"2.4ghz": "bg", "5ghz": "a", "auto": ""}[wifi.band]
    if wifi.channel and not band:
        raise ProvisioningError("A fixed channel requires an explicit band")
    lines = [
        "[connection]",
        f"id={_value(config.router.name)}",
        f"uuid={profile_uuid(config)}",
        "type=wifi",
        f"interface-name={_value(wifi.interface)}",
        "autoconnect=false",
        "",
        "[wifi]",
        "mode=ap",
        f"ssid={_value(wifi.ssid)}",
    ]
    if band:
        lines.append(f"band={band}")
    if wifi.channel:
        lines.append(f"channel={wifi.channel}")
    lines.extend(
        [
            "",
            "[wifi-security]",
            "key-mgmt=wpa-psk",
            f"psk={_value(password)}",
            "",
            "[ipv4]",
            "method=shared",
            f"address1={wifi.address}",
            "never-default=true",
            "",
            "[ipv6]",
            "method=disabled",
            "",
        ]
    )
    return "\n".join(lines)
