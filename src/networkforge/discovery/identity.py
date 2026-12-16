"""! @brief Optional local identity enrichment with no database redistribution."""

import asyncio
import os
import re
from ipaddress import IPv4Address
from pathlib import Path


def _vendors() -> dict[str, str]:
    path = Path(os.environ.get("PREFIX") or "/usr") / "share/nmap/nmap-mac-prefixes"
    try:
        with path.open(errors="replace") as source:
            return {
                parts[0].upper(): parts[1]
                for line in source
                if len(parts := line.strip().split(None, 1)) == 2
                and re.fullmatch("[0-9a-fA-F]{6}", parts[0])
            }
    except OSError:
        return {}


def _identity(
    mac: str | None, vendors: dict[str, str], reported: str | None
) -> tuple[bool | None, str | None]:
    if not mac or not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", mac):
        return None, None
    first = int(mac[:2], 16)
    if first & 1 or mac == "00:00:00:00:00:00":
        return None, None
    if first & 2:
        return True, None
    return False, reported or vendors.get(mac.replace(":", "").upper()[:6])


async def _lookup(ip: str, mdns: bool, timeout: float) -> str | None:
    address = str(IPv4Address(ip))
    command = (
        ["avahi-resolve-address", "-4", address]
        if mdns
        else ["dig", "-r", "-x", address, "+short", "+tries=1"]
    )
    try:
        proc = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
    except OSError:
        return None
    try:
        async with asyncio.timeout(timeout):
            data, _ = await proc.communicate()
    except (TimeoutError, asyncio.CancelledError) as exc:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await proc.communicate()
        if isinstance(exc, asyncio.CancelledError):
            raise
        return None
    if not proc.returncode:
        for line in data.decode(errors="replace").splitlines():
            parts = line.split()
            if mdns and parts[:1] == [address]:
                parts = parts[1:]
            elif mdns:
                continue
            if len(parts) == 1 and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,252}", parts[0]):
                return parts[0].rstrip(".")
    return None
