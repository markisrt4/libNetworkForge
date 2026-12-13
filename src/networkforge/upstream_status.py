"""! @brief Observe the existing routing policy without opening a VPN bypass."""

import json
import subprocess
import time
from dataclasses import dataclass
from typing import TypedDict

from .nm_backend import run_nmcli


class Snapshot(TypedDict, total=False):
    """! @brief Missing fields are unknown, never a successful test."""

    local: bool
    upstream: bool
    associated: bool
    address: bool
    route: bool
    dns: bool
    internet: bool
    portal: bool
    cable: bool
    active: str
    saved: dict[str, str]
    vpn: bool
    observed: float


@dataclass
class Preference:
    """! @brief Change only the upstream Wi-Fi metric after sustained evidence."""

    metric: int = 600
    since: float = 0
    candidate: int = 600

    def desired(self, wired: int, wireless: int, now: float) -> int:
        """! @brief Prefer wired metric 100 unless it has failed and Wi-Fi is usable.
        @param self Preference instance.
        @param wired Passive NM IPv4 connectivity enum.
        @param wireless Passive NM IPv4 connectivity enum.
        @param now Monotonic seconds.
        @return Desired runtime metric.
        """
        target = 50 if wired in (1, 2, 3) and wireless == 4 else 600
        if target != self.candidate:
            self.candidate = target
            self.since = now
        return target if now - self.since >= 15 else self.metric


def observe(wired: str, wifi: str, lan: str, probe: str) -> Snapshot:
    """! @brief Observe IPv4 and optionally verify a trusted HTTPS 204 endpoint.
    @param wired Configured cable device.
    @param wifi Configured wireless device.
    @param lan Protected management device.
    @param probe Empty or operator-approved HTTPS URL.
    @return Partial independent observations.
    """
    result = Snapshot(observed=time.monotonic())
    rows = run_nmcli(["-t", "-f", "DEVICE,STATE", "device", "status"])
    devices = {line.partition(":")[0] for line in rows.splitlines() if line.endswith(":connected")}
    result["local"] = lan in devices
    result["upstream"] = bool(devices & {wired, wifi})
    routes = json.loads(
        subprocess.check_output(["ip", "-j", "-4", "route", "show", "default"], timeout=2)
    )
    routes.sort(key=lambda r: r.get("metric", 0))
    result["route"] = bool(routes)
    if routes and routes[0].get("dev") in (wired, wifi):
        result["cable"] = routes[0]["dev"] == wired
    if not result["upstream"] and not routes:
        result["internet"] = False
    elif probe:
        # No interface binding, redirects, proxy, alternate DNS or firewall exceptions.
        check = subprocess.run(
            [
                "curl",
                "-q",
                "--noproxy",
                "*",
                "--proto",
                "=https",
                "--max-time",
                "4",
                "-so",
                "/dev/null",
                "-w",
                "%{http_code}",
                probe,
            ],
            check=False,
            capture_output=True,
            timeout=5,
        )
        if check.returncode == 0:
            result["dns"] = True
            if check.stdout == b"204":
                result["internet"] = True
        elif check.returncode == 6:
            result["dns"] = False
    return result
