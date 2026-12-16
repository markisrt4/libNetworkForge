"""! @brief Read-only inspection and opt-in diagnostics."""

from .diagnostics import Attempt, Connectivity, Health, Outcome, Probe, Report, diagnose
from .inspection import Address, Link, Neighbor, Route, Rule, Snapshot, preferred_ipv4, snapshot
from .local import Device, DiscoveryError, parse_hosts, scan

__all__ = [
    "Address",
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
    "diagnose",
    "parse_hosts",
    "preferred_ipv4",
    "scan",
    "snapshot",
]
