"""Transport-independent internet operations for trusted application callers."""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from threading import Lock
from typing import Literal

from .api import StatusSource
from .status import Evidence, protection_status

RadioTransport = Callable[[dict[str, str]], dict[str, object]]
ACTIONS = frozenset(("status", "scan", "connect", "disconnect", "forget", "cancel"))


@dataclass(frozen=True)
class InternetResult:
    """Semantic outcome independent of HTTP status codes."""

    kind: Literal["success", "accepted", "invalid", "busy", "limited", "unavailable"]
    body: dict[str, object]


def connection_state(data: Mapping[str, object]) -> str:
    """Summarize a fresh sample independently of VPN protection and job outcome."""
    phase = data.get("phase")
    if phase == "scan":
        return "scanning"
    if phase == "connect":
        if data.get("associated") and data.get("address") is False:
            return "configuring"
        return "connecting"
    if data.get("internet") is True:
        return "online"
    if data.get("portal") and not data.get("cable"):
        return "sign_in"
    if data.get("error") and data.get("error") != "cancelled":
        return "failed"
    if data.get("associated") and not data.get("address"):
        return "associated"
    if data.get("upstream") or data.get("address"):
        return "unverified"
    if data.get("upstream") is False:
        return "disconnected"
    return "unknown"


class InternetService:
    """Execute bounded operations through an injected radio transport.

    Callers must authenticate and authorize requests before invoking this service.
    """

    def __init__(
        self,
        transport: RadioTransport,
        source: StatusSource | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.transport = transport
        self.source = source
        self.clock = clock
        self.calls: list[float] = []
        self.lock = Lock()

    @staticmethod
    def evidence(data: Mapping[str, object]) -> Evidence:
        """Convert radio evidence without asserting VPN protection."""
        online = data.get("internet")
        stamp = data.get("observed")
        return Evidence(
            stamp if isinstance(stamp, float) else -1,
            internet=online if isinstance(online, bool) else None,
        )

    def observe(self) -> Evidence:
        """Return the current radio observation."""
        return self.evidence(self.transport({"action": "status"}))

    def execute(self, action: str, args: Mapping[str, str]) -> InternetResult:
        """Validate operation shape, rate-limit and execute."""
        keys = set(args)
        valid = (
            action in ("status", "scan", "disconnect", "cancel")
            and not keys
            or action == "forget"
            and keys == {"saved"}
            or action == "connect"
            and keys in ({"id", "password"}, {"saved"}, {"name", "mode", "password"})
        )
        if not valid or not all(isinstance(value, str) for value in args.values()):
            return InternetResult("invalid", {"error": "invalid_request"})
        with self.lock:
            now = self.clock()
            self.calls = [stamp for stamp in self.calls if now - stamp < 60]
            if len(self.calls) >= 120:
                return InternetResult("limited", {"error": "slow_down"})
            self.calls.append(now)
        try:
            body = dict(self.transport({"action": action, **args}))
            if action == "status":
                evidence = self.source.observe() if self.source else self.evidence(body)
                body["connectionState"] = connection_state(body)
                body["protection"] = protection_status(evidence, self.clock()).value
                return InternetResult("success", body)
        except (OSError, ValueError, TypeError, RuntimeError):
            return InternetResult("unavailable", {"error": "unavailable"})
        if body.get("error") == "busy":
            return InternetResult("busy", {"error": "busy"})
        if body.get("error"):
            return InternetResult("invalid", {"error": "invalid_request"})
        phase = body.get("phase")
        if phase not in ("scan", "connect", "cancel", "cancelling", "forget", "disconnect"):
            return InternetResult("unavailable", {"error": "unavailable"})
        return InternetResult("accepted", {"phase": "cancelling" if phase == "cancel" else phase})
