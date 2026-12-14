"""Read-only appliance API for authenticated HTTPS integration."""

from collections.abc import Callable
from typing import NotRequired, Protocol, TypedDict

from .status import Evidence, fresh, protection_status


class StatusSource(Protocol):
    """Provide one consistent observation from the network and VPN adapters."""

    def observe(self) -> Evidence | None:
        """Return a fresh observation, or None when observation is unavailable."""
        ...


class StatusBody(TypedDict):
    """Customer-facing response without identifiers or credentials."""

    simulation: NotRequired[bool]
    protection: str
    internet: bool | None


class ErrorBody(TypedDict):
    """Stable error response shared by transport adapters."""

    error: str


def get_status(
    source: StatusSource,
    clock: Callable[[], float],
    *,
    authenticated: bool,
    secure_transport: bool,
) -> tuple[int, StatusBody | ErrorBody]:
    """Return the status endpoint's HTTP code and JSON-ready body.

    The server integration must derive both access flags from trusted
    middleware before calling this function.
    """
    if secure_transport is not True:
        return 403, {"error": "secure_transport_required"}
    if authenticated is not True:
        return 401, {"error": "authentication_required"}
    try:
        evidence = source.observe()
        now = clock()
        state = protection_status(evidence, now)
    except (OSError, RuntimeError, ValueError):
        return 503, {"error": "status_unavailable"}
    internet = evidence.internet if evidence and fresh(evidence, now) else None
    if evidence and evidence.simulation:
        return 200, {"simulation": True, "protection": state.value, "internet": internet}
    return 200, {"protection": state.value, "internet": internet}
