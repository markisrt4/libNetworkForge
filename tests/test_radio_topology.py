"""Regression tests for hardware-independent radio planning."""

import pytest

from networkforge.nm_backend import LifecycleError
from networkforge.radio_topology import Policy, RadioInterface, plan_radios


def test_auto_prefers_independent_radios() -> None:
    lan = RadioInterface("ap", "phy1", access_point=True, concurrent_qualified=True)
    shared = RadioInterface("sta", "phy1", station=True, concurrent_qualified=True)
    independent = RadioInterface("usb", "phy2", station=True)
    plan = plan_radios((lan, shared, independent))
    assert plan.policy is Policy.DUAL
    assert plan.upstream == independent


def test_qualified_shared_radio() -> None:
    lan = RadioInterface("ap", "phy1", access_point=True, concurrent_qualified=True)
    sta = RadioInterface("sta", "phy1", station=True, concurrent_qualified=True)
    assert plan_radios((lan, sta), Policy.SINGLE).upstream == sta


def test_unqualified_shared_radio_rejected() -> None:
    lan = RadioInterface("ap", "phy1", access_point=True)
    sta = RadioInterface("sta", "phy1", station=True)
    with pytest.raises(LifecycleError):
        plan_radios((lan, sta))


def test_wired_only() -> None:
    lan = RadioInterface("ap", "phy1", access_point=True)
    plan = plan_radios((lan,), wired_available=True)
    assert plan.policy is Policy.WIRED
    assert plan.upstream is None


def test_ambiguous_assignment_rejected() -> None:
    lan = RadioInterface("ap", "phy1", access_point=True)
    sta = RadioInterface("sta", "phy2", station=True)
    other = RadioInterface("other", "phy3", station=True)
    with pytest.raises(LifecycleError):
        plan_radios((lan, sta, other))


def test_duplicate_identity_rejected() -> None:
    lan = RadioInterface("ap", "phy1", access_point=True)
    with pytest.raises(LifecycleError):
        plan_radios((lan, lan), wired_available=True)
