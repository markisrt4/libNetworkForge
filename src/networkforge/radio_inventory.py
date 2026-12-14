"""! @brief Correlate Linux radio observations without mutating interfaces."""

import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .nm_backend import LifecycleError
from .radio_discovery import RadioIdentity, discover_radios

Reader = Callable[[list[str]], str]
SYSFS = Path("/sys/class/net")


def query(args: list[str]) -> str:
    """! @brief Read optional driver metadata with a bounded deadline.
    @param args Fixed argument vector.
    @return Output or an empty string when unavailable.
    """
    try:
        return subprocess.check_output(
            args, text=True, timeout=3, stderr=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"}
        ).strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def _attribute(path: Path) -> str:
    try:
        value = path.read_text().strip()
        return value if value.isprintable() and len(value) <= 256 else ""
    except (OSError, UnicodeError):
        return ""


def address(value: str) -> str:
    """! @brief Normalize an individual nonzero link address.
    @param value Raw observation.
    @return Canonical address or empty for unusable data.
    """
    if re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", value):
        raw = bytes.fromhex(value.replace(":", ""))
        if any(raw) and not raw[0] & 1:
            return value.lower()
    return ""


@dataclass(frozen=True)
class Observation:
    """! @brief Separate transient Linux state from adapter and port evidence."""

    radio: RadioIdentity
    permanent: str = ""
    runtime: str = ""
    usb: str = ""
    serial: str = ""
    port: str = ""
    driver: str = ""
    firmware: str = ""
    nm_path: str = ""


@dataclass(frozen=True)
class Selector:
    """! @brief All supplied constraints are mandatory, never fall back after a mismatch."""

    permanent: str = ""
    usb: str = ""
    serial: str = ""
    port: str = ""
    driver: str = ""

    def confidence(self) -> str:
        """! @brief Classify selector strength before uniqueness checks.
        @param self Configured selector.
        @return Identity scope.
        """
        if self.permanent and not address(self.permanent):
            return "unknown"
        if self.permanent or (self.serial and self.usb):
            return "adapter"
        return "port" if self.port and self.usb else "unknown"

    def resolve(self, rows: tuple[Observation, ...]) -> Observation:
        """! @brief Match exactly one logical interface.
        @param self Configured selector.
        @param rows Fresh observations.
        @return Unique match.
        @exception LifecycleError If missing, ambiguous or insufficient.
        """
        matches = [
            r
            for r in rows
            if (not self.permanent or address(self.permanent) == r.permanent)
            and (not self.usb or self.usb == r.usb)
            and (not self.serial or self.serial == r.serial)
            and (not self.port or self.port == r.port)
            and (not self.driver or self.driver == r.driver)
        ]
        if self.confidence() == "unknown" or len(matches) != 1:
            raise LifecycleError("No unique adapter identity")
        return matches[0]


def inventory(
    sysfs: Path = SYSFS, read: Reader = query, *, details: bool = True
) -> tuple[Observation, ...]:
    """! @brief Correlate nearest USB parent and optional runtime metadata.
    @param sysfs Network class directory.
    @param read Bounded command reader.
    @param details Include optional NetworkManager and driver queries.
    @return Observations without assigning roles.
    """
    rows = []
    for radio in discover_radios(sysfs):
        name = radio.name
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}", name):
            raise LifecycleError("Invalid adapter name")
        device = Path(radio.device)
        usb = serial = port = ""
        for parent in (device, *device.parents):
            if (parent / "idVendor").exists() or (parent / "idProduct").exists():
                pair = _attribute(parent / "idVendor") + ":" + _attribute(parent / "idProduct")
                if re.fullmatch("[0-9a-fA-F]{4}:[0-9a-fA-F]{4}", pair):
                    usb, serial, port = pair.lower(), _attribute(parent / "serial"), str(parent)
                break
        info = (
            dict(
                re.findall(
                    r"^(driver|firmware-version): (.+)$",
                    read(["ethtool", "-i", name]),
                    re.MULTILINE,
                )
            )
            if details
            else {}
        )
        nm = read(["nmcli", "-g", "GENERAL.DBUS-PATH", "device", "show", name]) if details else ""
        mac = read(["ethtool", "-P", name]).removeprefix("Permanent address: ")
        rows.append(
            Observation(
                radio,
                address(mac),
                address(_attribute(sysfs / name / "address")),
                usb,
                serial,
                port,
                info.get("driver", ""),
                info.get("firmware-version", ""),
                nm,
            )
        )
    return tuple(rows)


@dataclass(frozen=True)
class Capabilities:
    """! @brief Driver advertisements only. Empty fields indicate missing evidence."""

    modes: frozenset[str]
    channels: tuple[tuple[int, int, str], ...]
    combinations: tuple[str, ...]
    ciphers: frozenset[str]
    security: frozenset[str]

    @property
    def bands(self) -> frozenset[str]:
        """! @brief Derive advertised spectrum including restricted frequencies.
        @param self Frequency observations.
        @return Advertised bands in GHz.
        """
        return frozenset(
            label
            for low, high, label in (
                (2400, 2500, "2.4"),
                (4900, 5925, "5"),
                (5925, 7126, "6"),
                (57000, 71000, "60"),
            )
            if any(low <= freq < high for freq, _, _ in self.channels)
        )

    @property
    def limits(self) -> tuple[tuple[int, int], ...]:
        """! @brief Keep per-combination maxima paired to avoid mixing incompatible limits.
        @param self Driver advertisements.
        @return Pairs of total interfaces and simultaneous channels.
        """
        return tuple(
            (int(m[1]), int(m[2]))
            for row in self.combinations
            if (
                m := re.search(
                    r"total\s*<=\s*([1-9]\d{0,3}),\s*#channels\s*<=\s*([1-9]\d{0,3})\b", row
                )
            )
        )


def capabilities(radio: RadioIdentity, read: Reader = query) -> Capabilities:
    """! @brief Inspect iw without granting any advertised role.
    @param radio Runtime physical identity.
    @param read Read-only command adapter.
    @return Modes, frequencies, regulatory flags, combination limits and ciphers.
    """
    phy = Path(radio.phy).name
    if not re.fullmatch(r"phy[0-9]+", phy):
        raise LifecycleError("Invalid physical radio")
    output = read(["iw", "phy", phy, "info"])
    modes = set()
    ciphers = set()
    combos: list[str] = []
    channels = []
    section = ""
    for raw in output.splitlines():
        line = raw.strip()
        if line.endswith(":"):
            section = line.lower()
        if line.startswith("* "):
            item = line[2:].strip()
            if section == "supported interface modes:":
                modes.add(item)
            elif section == "supported ciphers:":
                ciphers.add(item)
            elif section == "valid interface combinations:":
                combos.append(item)
            match = re.fullmatch(r"(\d{3,6}) MHz \[(\d{1,3})\](.*)", item)
            if match:
                channels.append((int(match[1]), int(match[2]), match[3].strip()))
        elif (
            section == "valid interface combinations:"
            and combos
            and line.startswith(("#{", "total", "#channels"))
        ):
            combos[-1] += " " + line
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}", radio.name):
        raise LifecycleError("Invalid logical radio")
    nm = read(["nmcli", "-t", "-f", "WIFI-PROPERTIES", "device", "show", radio.name])
    security = frozenset(
        re.findall(r"^WIFI-PROPERTIES\.(WEP|WPA|WPA2|WPA3|SAE):yes$", nm, re.MULTILINE)
    )
    return Capabilities(
        frozenset(modes), tuple(channels), tuple(combos), frozenset(ciphers), security
    )
