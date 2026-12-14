"""! @brief Pure radio topology selection without hardware mutations."""

from dataclasses import dataclass
from enum import Enum

from .nm_backend import LifecycleError


class Policy(str, Enum):
    """! @brief Operator-selected topology policy."""

    AUTO = "auto"
    SINGLE = "single-radio"
    DUAL = "dual-radio"
    WIRED = "wired-uplink"


@dataclass(frozen=True)
class RadioInterface:
    """! @brief Discovered logical interface and physical radio capabilities."""

    name: str
    phy: str
    station: bool = False
    access_point: bool = False
    concurrent_qualified: bool = False


@dataclass(frozen=True)
class RadioPlan:
    """! @brief Proposed role assignment, not permission to modify hardware."""

    policy: Policy
    lan: RadioInterface
    upstream: RadioInterface | None


def plan_radios(
    interfaces: tuple[RadioInterface, ...],
    policy: Policy = Policy.AUTO,
    *,
    wired_available: bool = False,
) -> RadioPlan:
    """! @brief Select a unique supported topology without changing the system.

    @param interfaces Discovered interfaces with qualified capabilities.
    @param policy Requested topology.
    @param wired_available Whether wired uplink is available.
    @return Unique role assignment.
    @exception LifecycleError If no unique supported assignment exists.
    """
    names = {item.name for item in interfaces}
    if len(names) != len(interfaces) or any(
        not item.name or not item.phy for item in interfaces
    ):
        raise LifecycleError("Invalid radio inventory")
    dual: list[RadioPlan] = []
    single: list[RadioPlan] = []
    wired: list[RadioPlan] = []
    for lan in interfaces:
        if not lan.access_point:
            continue
        if wired_available:
            wired.append(RadioPlan(Policy.WIRED, lan, None))
        for upstream in interfaces:
            if upstream.name == lan.name or not upstream.station:
                continue
            if upstream.phy != lan.phy:
                dual.append(RadioPlan(Policy.DUAL, lan, upstream))
            elif upstream.concurrent_qualified and lan.concurrent_qualified:
                single.append(RadioPlan(Policy.SINGLE, lan, upstream))
    candidates = {
        Policy.DUAL: dual,
        Policy.SINGLE: single,
        Policy.WIRED: wired,
        Policy.AUTO: dual or single or wired,
    }[policy]
    if len(candidates) != 1:
        raise LifecycleError("No unique supported radio topology")
    return candidates[0]
