"""Private upstream service. The socket accepts only fixed operations and bounded JSON."""

import importlib
import json
import os
import secrets
import socketserver
import subprocess
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Protocol

from networkforge.nm_backend import LifecycleError, run_nmcli
from networkforge.radio_coordinator import RadioCoordinator, dedicated
from networkforge.upstream_control import MODES, Join, Radio, Wireless, associate
from networkforge.upstream_status import Preference, Snapshot, observe
from networkforge.upstream_wifi import NearbyNetwork, UpstreamAdapter, scan_upstream


def radio_errors() -> tuple[type[Exception], ...]:
    return (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
        importlib.import_module("dbus").DBusException,
    )


class Device(Radio, Protocol):
    """Upstream operations required by the shared job controller."""

    def current(self) -> str | None: ...
    def stage(self, join: Join) -> str: ...
    def remove(self, uid: str, forget: bool) -> None: ...


class Jobs(ABC):
    """Shared single-flight controller for the appliance and the simulator."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.lock = Lock()
        self.cancel = Event()
        self.phase = "idle"
        self.error = ""
        self.networks: dict[str, NearbyNetwork] = {}
        self.expires = 0.0
        self.snapshot: Snapshot = {}

    @abstractmethod
    def scan(self) -> list[NearbyNetwork]: ...

    @abstractmethod
    def run(self, action: str, target: Join | str) -> None: ...

    def request(self, action: str, args: dict[str, str]) -> dict[str, object]:
        with self.lock:
            if action == "status" and not args:
                snapshot = self.snapshot
                fresh = 0 <= self.clock() - snapshot.get("observed", -10) < 10
                return {
                    **(snapshot if fresh else {}),
                    "phase": self.phase,
                    "error": self.error,
                    "networks": [
                        {**asdict(n), "id": key, "security": MODES.get(n.security, "unsupported")}
                        for key, n in self.networks.items()
                    ]
                    if self.expires > self.clock()
                    else [],
                }
            if action == "cancel" and not args and self.phase == "connect":
                self.cancel.set()
                return {"phase": "cancelling"}
            if self.phase != "idle":
                return {"error": "busy"}
            target: Join | str = ""
            if action == "connect" and set(args) == {"id", "password"}:
                if args["id"] not in self.networks:
                    raise ValueError
                network = self.networks[args["id"]]
                if self.expires <= self.clock() or network.security not in MODES:
                    raise ValueError
                target = Join(network.name, MODES[network.security], args["password"])
            elif action == "connect" and set(args) == {"name", "mode", "password"}:
                target = Join(args["name"], args["mode"], args["password"], True)
            elif action in ("forget", "connect") and set(args) == {"saved"}:
                target = args["saved"]
                if target not in self.snapshot.get("saved", {}):
                    raise ValueError
            elif action not in ("scan", "disconnect") or args:
                raise ValueError
            if action == "scan":
                self.networks = {}
                self.expires = 0
            self.cancel.clear()
            self.phase = action
            self.error = ""
            Thread(target=self.run, args=(action, target), daemon=True).start()
            return {"phase": action}

    def execute(self, radio: Device, action: str, target: Join | str) -> None:
        previous = radio.current()
        if action == "scan":
            rows = self.scan()
            self.networks = {secrets.token_hex(12): row for row in rows[:128]}
            self.expires = self.clock() + 180
        elif action == "connect":
            uid = radio.stage(target) if isinstance(target, Join) else target
            associate(radio, uid, previous, self.cancel)
        elif action == "forget" and isinstance(target, str):
            radio.remove(target, True)
        elif previous:
            radio.remove(previous, False)
        radio.current()


class Controller(Jobs):
    """One mutation at a time, with independent cached reads and cancellation."""

    def __init__(
        self,
        adapter: UpstreamAdapter,
        lan: str,
        wired: str,
        probe: str,
        vpn: str = "",
        state_directory: Path = Path("/var/lib/networkforge-radio"),
    ) -> None:
        super().__init__()
        self.adapter = adapter
        self.coordinator = RadioCoordinator()
        self.reconciled = False
        self.lan = lan
        self.wired = wired
        self.probe = probe
        self.vpn = vpn
        self.preference = Preference()
        self.state_directory = state_directory

    def radio(self) -> Wireless:
        plan = dedicated(self.adapter.mac, self.adapter.lan_mac, probe=True)
        if not plan.upstream:
            raise LifecycleError("unavailable")
        bound = UpstreamAdapter(
            plan.upstream.name, self.adapter.mac, plan.lan.name, self.adapter.lan_mac
        )
        if self.wired in {bound.interface, bound.lan_interface}:
            raise LifecycleError("Conflicting wired assignment")
        return Wireless(bound, self.state_directory, self.lan)

    def reconcile(self, radio: Wireless) -> None:
        """Revalidate the AP and clean interrupted trials before accepting writes."""
        if self.coordinator.quarantined:
            self.coordinator.recover(radio.adapter.plan, radio.reconcile)
            self.reconciled = True
        elif not self.reconciled:
            with self.coordinator.acquire(radio.adapter.plan, radio.released):
                if not radio.reconcile():
                    raise LifecycleError("unavailable")
                self.reconciled = True

    def monitor(self) -> None:
        last = None
        while True:
            data: Snapshot = {}
            try:
                try:
                    radio = self.radio()
                except radio_errors():
                    data = observe(self.wired, "", self.adapter.lan_interface, self.probe)
                    raise
                data = observe(
                    self.wired, radio.adapter.interface, radio.adapter.lan_interface, self.probe
                )
                if self.vpn:
                    data["vpn"] = (
                        self.vpn
                        in run_nmcli(["-g", "UUID", "connection", "show", "--active"]).splitlines()
                    )
                if not self.reconciled or self.coordinator.quarantined:
                    with radio.store.lifecycle_lock():
                        self.reconcile(radio)
                data["saved"] = radio.saved()
                uid = radio.current()
                data["local"] = True
                data["associated"] = radio.associated()
                data["address"] = bool(
                    run_nmcli(
                        ["-g", "IP4.ADDRESS", "device", "show", radio.adapter.interface]
                    ).strip()
                )
                if uid and uid in data["saved"]:
                    data["active"] = uid
                    wifi = radio.connectivity(radio.adapter.interface)
                    if wifi:
                        data["portal"] = wifi == 2
                    wired = radio.connectivity(self.wired)
                    if last != uid:
                        self.preference = Preference()
                    last = uid
                    metric = self.preference.desired(wired, wifi, time.monotonic())
                    if metric != self.preference.metric:
                        with (
                            radio.store.lifecycle_lock(),
                            self.coordinator.acquire(radio.adapter.plan, radio.released),
                        ):
                            radio.metric(uid, metric)
                            self.preference.metric = metric
                else:
                    last = None
            except radio_errors():
                # A missing USB radio must not suppress independent cable evidence.
                if not data.get("associated"):
                    data.pop("active", None)
            self.snapshot = data
            time.sleep(3)

    def scan(self) -> list[NearbyNetwork]:
        return scan_upstream(self._scanning)

    def run(self, action: str, target: Join | str) -> None:
        error = ""
        try:
            radio = self.radio()
            with radio.store.lifecycle_lock():
                self.reconcile(radio)
                with self.coordinator.acquire(radio.adapter.plan, radio.released):
                    self._scanning = radio.adapter
                    self.execute(radio, action, target)
        except radio_errors() as exc:
            error = "unavailable"
            if isinstance(exc, LifecycleError) and str(exc) in {
                "cancelled",
                "timeout",
                "credentials_needed",
                "not_found",
                "address_failed",
                "unable_to_connect",
            }:
                error = str(exc)
        finally:
            with self.lock:
                self.phase = "idle"
                self.error = error


class Handler(socketserver.StreamRequestHandler):
    timeout = 2
    controller: Controller

    def handle(self) -> None:
        try:
            raw = self.rfile.readline(4097)
            if len(raw) > 4096 or not raw.endswith(b"\n"):
                raise ValueError
            data = json.loads(raw)
            if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
                raise ValueError
            result = self.controller.request(data.pop("action"), data)
        except (KeyError, ValueError, TypeError, RecursionError):
            result = {"error": "invalid_request"}
        self.wfile.write(json.dumps(result).encode() + b"\n")


if __name__ == "__main__":
    config = json.loads(
        Path(
            os.environ.get("NETWORKFORGE_RADIO_CONFIG", "/etc/networkforge/radio.json")
        ).read_text()
    )
    Handler.controller = Controller(
        UpstreamAdapter(**config["adapter"]),
        config["lan_uuid"],
        config["wired"],
        config.get("probe", ""),
        config.get("vpn_uuid", ""),
        Path(os.environ.get("NETWORKFORGE_RADIO_STATE", "/var/lib/networkforge-radio")),
    )
    # Keep independent cable observations available during wireless hotplug.
    importlib.import_module("dbus").SystemBus(private=True).close()
    path = Path(os.environ.get("NETWORKFORGE_RADIO_SOCKET", "/run/networkforge-radio/control"))
    path.unlink(missing_ok=True)
    with socketserver.UnixStreamServer(str(path), Handler) as server:
        os.chmod(path, 0o660)
        Thread(target=Handler.controller.monitor, daemon=True).start()
        server.serve_forever()
