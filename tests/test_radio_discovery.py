"""Tests for read-only radio inventory and explicit qualification."""

from pathlib import Path

import pytest

from networkforge.nm_backend import LifecycleError
from networkforge.radio_discovery import RadioIdentity, discover_radios, qualify_interfaces
from networkforge.radio_topology import Policy, plan_radios


def test_discover_shared_phy(tmp_path: Path) -> None:
    net = tmp_path / "net"
    net.mkdir()
    device = tmp_path / "usb"
    device.mkdir()
    phy = tmp_path / "phy"
    phy.mkdir()
    (phy / "device").symlink_to(device)
    for name in ("ap", "sta"):
        interface = net / name
        interface.mkdir()
        (interface / "phy80211").symlink_to(phy)
    (net / "eth0").mkdir()
    inventory = discover_radios(net)
    assert inventory == (
        RadioIdentity("ap", str(phy), str(device)),
        RadioIdentity("sta", str(phy), str(device)),
    )
    roles = qualify_interfaces(inventory, frozenset({"sta"}), frozenset({"ap"}))
    with pytest.raises(LifecycleError):
        plan_radios(roles, Policy.SINGLE)
    qualified = qualify_interfaces(
        inventory, frozenset({"sta"}), frozenset({"ap"}), frozenset({str(device)})
    )
    assert plan_radios(qualified, Policy.SINGLE).policy is Policy.SINGLE


def test_broken_phy_rejected(tmp_path: Path) -> None:
    interface = tmp_path / "wlan0"
    interface.mkdir()
    (interface / "phy80211").symlink_to(tmp_path / "missing")
    with pytest.raises(LifecycleError):
        discover_radios(tmp_path)


def test_stale_qualification_rejected() -> None:
    with pytest.raises(LifecycleError):
        qualify_interfaces((), frozenset({"sta"}), frozenset())
