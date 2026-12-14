"""In-memory hardware for the shared wireless controller and status policy."""

import secrets
import time
from collections.abc import Callable
from threading import Lock

from backend.broker import Jobs
from backend.status import Evidence, protection_status
from networkforge.nm_backend import LifecycleError
from networkforge.upstream_control import Join
from networkforge.upstream_wifi import NearbyNetwork

NETWORKS = [
    NearbyNetwork("Garden Studio", 92, "WPA2"),
    NearbyNetwork("Reading Room", 79, "WPA3"),
    NearbyNetwork("Guest Lounge", 70, "--"),
    NearbyNetwork("Hotel Lobby", 60, "--"),
    NearbyNetwork("No Internet", 42, "--"),
    NearbyNetwork("Office Enterprise", 30, "WPA2 802.1X"),
]


class Simulation(Jobs):
    """One virtual appliance, with no bus, subprocess, filesystem or radio access."""

    simulation = True

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(clock)
        self.sleep = sleep
        self.fault = ""
        self.reconnect: str | None = None
        self.device_lock = Lock()
        self.saved: dict[str, str] = {}
        self.active: str | None = None
        self.trial: tuple[str, str, bool] | None = None
        self.ready = 0.0
        self.cable = False
        self.vpn = "off"
        self.authorized = False

    def scan(self) -> list[NearbyNetwork]:
        self.sleep(0.5)
        if self.fault == "removed":
            raise LifecycleError("unavailable")
        return list(NETWORKS)

    def current(self) -> str | None:
        return self.active

    def stage(self, join: Join) -> str:
        uid = secrets.token_hex(8)
        self.trial = (uid, join.name, join.password in ("", "demo-pass"))
        return uid

    def activate(self, uid: str) -> None:
        self.ready = self.clock() + 3

    def state(self, uid: str) -> tuple[int, int]:
        if self.fault in ("timeout", "removed"):
            raise LifecycleError("timeout" if self.fault == "timeout" else "unavailable")
        if self.clock() < self.ready:
            return 40, 0
        if self.fault == "dhcp":
            return 120, 5
        if self.trial and not self.trial[2]:
            return 120, 7
        return 100, 0

    def finish(self, uid: str) -> None:
        with self.device_lock:
            if self.trial:
                self.saved[uid] = self.trial[1]
                self.trial = None
            self.active = uid
            self.authorized = False

    def rollback(self, uid: str, previous: str | None) -> None:
        self.trial = None
        self.active = previous if self.fault != "removed" else None

    def remove(self, uid: str, forget: bool) -> None:
        with self.device_lock:
            if uid == self.active:
                self.active = None
            if forget:
                del self.saved[uid]

    def run(self, action: str, target: Join | str) -> None:
        error = ""
        try:
            self.execute(self, action, target)
        except LifecycleError as exc:
            error = str(exc)
        finally:
            with self.lock:
                self.error = error
                self.phase = "idle"

    def observe(self) -> Evidence:
        """Provide explicitly synthetic evidence to the application service."""
        with self.device_lock:
            return self._sample()[2]

    def _sample(self) -> tuple[str | None, bool, Evidence]:
        name = self.saved.get(self.active or "")
        portal = name == "Hotel Lobby" and not self.authorized
        online = self.cable or bool(
            name
            and name != "No Internet"
            and not portal
            and self.fault not in ("dns", "offline", "removed")
        )
        return (
            name,
            portal,
            Evidence(
                simulation=True,
                observed_at=self.clock(),
                internet=online,
                tunnel_verified=self.vpn == "on",
                firewall_verified=True,
                traffic_blocked=False,
                connecting=self.vpn == "connecting",
                bypass_authorized=self.vpn == "off",
            ),
        )

    def transport(self, data: dict[str, str]) -> dict[str, object]:
        """Adapt the synthetic device to the shared radio transport."""
        args = data.copy()
        return self.request(args.pop("action"), args)

    def request(self, action: str, args: dict[str, str]) -> dict[str, object]:
        with self.device_lock:
            if action == "scenario":
                value = args.get("value")
                if value in ("wired", "wireless"):
                    self.cable = value == "wired"
                elif value in ("dns", "dhcp", "timeout", "offline", "removed", "recover"):
                    if value == "removed" and self.active:
                        self.reconnect, self.active = self.active, None
                    if value == "recover" and self.reconnect in self.saved:
                        self.active, self.reconnect = self.reconnect, None
                    self.fault = "" if value == "recover" else value
                elif value == "authorize":
                    self.authorized = True
                elif value in ("on", "off", "connecting"):
                    self.vpn = value
                else:
                    raise ValueError
            name, portal, evidence = self._sample()
            now = evidence.observed_at
            online = evidence.internet is True
            self.snapshot = {
                "observed": now,
                "local": True,
                "associated": bool(name),
                "address": bool(name),
                "route": bool(name or self.cable),
                "dns": bool(online),
                "upstream": bool(name or self.cable),
                "saved": self.saved.copy(),
                "portal": portal,
                "internet": online,
                "cable": self.cable,
            }
            if self.active:
                self.snapshot["active"] = self.active
            result = (
                super().request("status", {})
                if action == "scenario"
                else super().request(action, args)
            )
            result["simulation"] = True
            result["protection"] = protection_status(evidence, now).value
            return result
