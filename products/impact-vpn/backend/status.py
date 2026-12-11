"""Pure appliance status policy; no network mutation or hardware access."""

from dataclasses import dataclass
from enum import Enum
from math import isfinite


class Protection(str, Enum):
    """Customer-visible protection state."""

    UNKNOWN = "unknown"
    OFFLINE = "offline"
    CONNECTING = "connecting"
    BLOCKED = "blocked"
    PROTECTED = "protected"
    UNPROTECTED = "unprotected"


@dataclass(frozen=True)
class Evidence:
    """Single backend observation using a monotonic clock."""

    observed_at: float
    internet: bool | None = None
    tunnel_verified: bool | None = None
    firewall_verified: bool | None = None
    traffic_blocked: bool | None = None
    connecting: bool = False
    bypass_authorized: bool = False


def protection_status(
    evidence: Evidence | None, now: float, max_age: float = 10.0
) -> Protection:
    """Return a conservative state from fresh, consistent observations."""
    if evidence is None or not all(
        isfinite(value) for value in (now, max_age, evidence.observed_at)
    ):
        return Protection.UNKNOWN
    if max_age <= 0 or not 0 <= now - evidence.observed_at <= max_age:
        return Protection.UNKNOWN
    if evidence.traffic_blocked is True:
        return Protection.BLOCKED
    if evidence.internet is False:
        return Protection.OFFLINE
    if evidence.connecting:
        return Protection.CONNECTING
    if (
        evidence.internet is True
        and evidence.tunnel_verified is True
        and evidence.firewall_verified is True
        and evidence.traffic_blocked is False
        and not evidence.bypass_authorized
    ):
        return Protection.PROTECTED
    if (
        evidence.internet is True
        and evidence.traffic_blocked is False
        and evidence.bypass_authorized
    ):
        return Protection.UNPROTECTED
    return Protection.UNKNOWN
