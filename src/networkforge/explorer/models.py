"""! @brief Shared typed inspection responses."""

from ipaddress import IPv4Network

from pydantic import BaseModel

from ..discovery import AddressSummary, DiscoveryError, Route, Rule, Snapshot
from ..discovery.local import connected_interface
from .policy import Policy


class Routing(BaseModel):
    """! @brief All next hops and routing policy."""

    routes: list[Route]
    defaults: list[Route]
    rules: list[Rule]


class Servers(BaseModel):
    """! @brief Visible resolver addresses."""

    configured: list[str]
    upstream: list[str]


class Subnet(BaseModel):
    """! @brief Operator-approved directly connected range."""

    cidr: str
    interface: str


class Overview(BaseModel):
    """! @brief Consolidated snapshot and interface roles."""

    snapshot: Snapshot
    summary: AddressSummary
    vpn_interfaces: list[str]
    subnets: list[Subnet]


class Health(BaseModel):
    """! @brief Process readiness independent of network connectivity."""

    ready: bool = True


def _eligible(data: Snapshot, policy: Policy) -> list[Subnet]:
    result = []
    for cidr in policy.allowed:
        try:
            result.append(Subnet(cidr=cidr, interface=connected_interface(data, IPv4Network(cidr))))
        except DiscoveryError:
            continue
    return result
