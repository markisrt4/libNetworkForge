"""In-memory hardware for the shared wireless controller and status policy."""

import secrets
import time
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

    def __init__(self) -> None:
        super().__init__()
        self.device_lock = Lock()
        self.saved: dict[str, str] = {}
        self.active: str | None = None
        self.trial: tuple[str, str, bool] | None = None
        self.ready = 0.0
        self.cable = False
        self.vpn = "off"
        self.authorized = False

    def scan(self) -> list[NearbyNetwork]:
        time.sleep(0.5)
        return list(NETWORKS)

    def current(self) -> str | None:
        return self.active

    def stage(self, join: Join) -> str:
        uid = secrets.token_hex(8)
        self.trial = (uid, join.name, join.password in ("", "demo-pass"))
        return uid

    def activate(self, uid: str) -> None:
        self.ready = time.monotonic() + 3

    def state(self, uid: str) -> tuple[int, int]:
        if time.monotonic() < self.ready:
            return 40, 0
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
        self.active = previous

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
            name = self.saved.get(self.active or "")
            portal = name == "Hotel Lobby" and not self.authorized
            online = self.cable or bool(name and name != "No Internet" and not portal)
            return Evidence(
                time.monotonic(),
                internet=online,
                tunnel_verified=self.vpn == "on",
                firewall_verified=True,
                traffic_blocked=False,
                connecting=self.vpn == "connecting",
                bypass_authorized=self.vpn == "off",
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
                elif value == "authorize":
                    self.authorized = True
                elif value in ("on", "off", "connecting"):
                    self.vpn = value
                else:
                    raise ValueError
            name = self.saved.get(self.active or "")
            portal = name == "Hotel Lobby" and not self.authorized
            online = self.cable or bool(name and name != "No Internet" and not portal)
            now = time.monotonic()
            self.snapshot = {
                "observed": now,
                "local": True,
                "associated": bool(name),
                "saved": self.saved.copy(),
                "portal": portal,
                "internet": online,
                "cable": self.cable,
            }
            if self.active:
                self.snapshot["active"] = self.active
            evidence = Evidence(
                now,
                internet=online,
                tunnel_verified=self.vpn == "on",
                firewall_verified=True,
                traffic_blocked=False,
                connecting=self.vpn == "connecting",
                bypass_authorized=self.vpn == "off",
            )
            result = (
                super().request("status", {})
                if action == "scenario"
                else super().request(action, args)
            )
            result["protection"] = protection_status(evidence, now).value
            return result
