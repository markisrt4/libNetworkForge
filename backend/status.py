"""Pure appliance status policy; no network mutation or hardware access."""

from dataclasses import dataclass
from enum import Enum
from sys import float_info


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
    simulation: bool = False


def _valid_clock(value: float) -> bool:
    """Reject booleans, nonnumeric values and invalid monotonic readings."""
    return type(value) in (float, int) and 0 <= value <= float_info.max


def fresh(evidence: Evidence, now: float, max_age: float = 10.0) -> bool:
    """Validate observations independently of VPN availability."""
    return (
        isinstance(evidence, Evidence)
        and all(_valid_clock(x) for x in (now, max_age, evidence.observed_at))
        and max_age > 0
        and 0 <= now - evidence.observed_at <= max_age
        and type(evidence.internet) is bool
    )


def protection_status(evidence: Evidence | None, now: float, max_age: float = 10.0) -> Protection:
    """Return a conservative state from fresh, consistent observations."""
    if not isinstance(evidence, Evidence) or not all(
        _valid_clock(value) for value in (now, max_age, evidence.observed_at)
    ):
        return Protection.UNKNOWN
    if max_age <= 0 or not 0 <= now - evidence.observed_at <= max_age:
        return Protection.UNKNOWN
    optional_flags = (
        evidence.internet,
        evidence.tunnel_verified,
        evidence.firewall_verified,
        evidence.traffic_blocked,
    )
    if any(flag is not None and type(flag) is not bool for flag in optional_flags):
        return Protection.UNKNOWN
    if type(evidence.connecting) is not bool or type(evidence.bypass_authorized) is not bool:
        return Protection.UNKNOWN

    if evidence.bypass_authorized and evidence.traffic_blocked is True:
        return Protection.UNKNOWN
    if evidence.traffic_blocked is True:
        if evidence.firewall_verified is True:
            return Protection.BLOCKED
        return Protection.UNKNOWN
    if evidence.internet is False:
        return Protection.OFFLINE
    if evidence.internet is not True:
        return Protection.UNKNOWN
    if evidence.connecting:
        return Protection.CONNECTING
    if evidence.traffic_blocked is not False:
        return Protection.UNKNOWN
    if evidence.bypass_authorized:
        return Protection.UNPROTECTED
    if evidence.tunnel_verified is True and evidence.firewall_verified is True:
        return Protection.PROTECTED
    return Protection.UNKNOWN
