"""! @brief Dependency-free settings screen observations."""

import asyncio
from datetime import UTC, datetime
from typing import Literal

from ._types import TypedDict
from .diagnostics import Report
from .inspection import Snapshot, snapshot


class AddressSummary(TypedDict):
    """! @brief Local address selection with independent evidence of reachability."""

    preferred: str | None
    lan: str | None
    vpn: str | None
    interface: str | None
    local: Literal["connected", "offline", "unknown"]
    internet: Literal["confirmed", "unconfirmed", "untested", "unavailable"]
    observed_at: str


def address_summary(state: Snapshot | None = None, report: Report | None = None) -> AddressSummary:
    """! @brief Summarize an existing observation or inspect without active tests.

    @param state Optional previously captured snapshot.
    @param report Optional matching diagnostic results.
    @return Settings fields suitable for JSON transport.
    """
    data = state if state is not None else snapshot()
    selected = data["preferred"] or data.get("lan") or data.get("vpn")
    name = next((a["interface"] for a in data["addresses"] if a["ip"] == selected), None)
    remote = report["internet"] if report else None
    result = AddressSummary(
        preferred=data["preferred"],
        lan=data.get("lan"),
        vpn=data.get("vpn"),
        interface=name,
        local="connected"
        if data.get("lan")
        else "unknown"
        if selected or data["warnings"]
        else "offline",
        internet="untested",
        observed_at=data.get("observed_at", datetime.now(UTC).isoformat()),
    )
    if remote:
        if remote["ok"]:
            result["internet"] = "confirmed"
        elif remote.get("attempts") and all(
            a["outcome"] == "unavailable" for a in remote["attempts"]
        ):
            result["internet"] = "unavailable"
        else:
            result["internet"] = "unconfirmed"
    return result


async def async_address_summary() -> AddressSummary:
    """! @brief Inspect off the caller's event loop without any probes.

    @return Settings fields for a GUI refresh.
    """
    return await asyncio.to_thread(address_summary)
