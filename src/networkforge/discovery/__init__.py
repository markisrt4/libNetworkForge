"""! @brief Read-only inspection and opt-in diagnostics."""

from .diagnostics import Attempt, Connectivity, Health, Outcome, Probe, Report, diagnose
from .inspection import Address, Link, Neighbor, Route, Rule, Snapshot, preferred_ipv4, snapshot
from .local import Device, DiscoveryError, parse_hosts, scan
from .summary import AddressSummary, address_summary, async_address_summary

__all__ = [
    "Address",
    "AddressSummary",
    "Attempt",
    "Connectivity",
    "Device",
    "DiscoveryError",
    "Health",
    "Link",
    "Neighbor",
    "Outcome",
    "Probe",
    "Report",
    "Route",
    "Rule",
    "Snapshot",
    "address_summary",
    "async_address_summary",
    "diagnose",
    "parse_hosts",
    "preferred_ipv4",
    "scan",
    "snapshot",
]
