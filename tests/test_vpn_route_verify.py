"""Tests for structural policy routing verification."""

import pytest

from networkforge.vpn_route_executor import RouteExecutionError
from networkforge.vpn_route_verify import verify_family

TERMINAL = {"priority": 2001, "src": "all", "iif": "wlan0", "action": "unreachable"}
LOOKUP = {"priority": 2000, "src": "all", "iif": "wlan0", "table": 1000}
ROUTE = {"dst": "default", "dev": "wg0", "scope": "link"}


def verify(rules, routes, active=True):
    verify_family(
        rules, routes, lan="wlan0", tunnel="wg0", table=1000, priority=2000, active=active
    )


def test_active():
    verify([LOOKUP, TERMINAL], [ROUTE])


def test_inactive():
    verify([TERMINAL], [], False)


@pytest.mark.parametrize(
    "rules,routes",
    [
        ([LOOKUP], [ROUTE]),
        ([LOOKUP, TERMINAL, TERMINAL], [ROUTE]),
        ([LOOKUP, TERMINAL], []),
        ([LOOKUP, TERMINAL], [{**ROUTE, "dev": "eth0"}]),
        ([LOOKUP, TERMINAL], [{**ROUTE, "gateway": "192.168.1.1"}]),
        ([{**LOOKUP, "fwmark": 1}, TERMINAL], [ROUTE]),
        ([LOOKUP, TERMINAL], [ROUTE, ROUTE]),
    ],
)
def test_invalid_state(rules, routes):
    with pytest.raises(RouteExecutionError):
        verify(rules, routes)


def test_inactive_residue():
    with pytest.raises(RouteExecutionError):
        verify([LOOKUP, TERMINAL], [], False)
