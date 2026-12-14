"""Synthetic hardware inventory and coordination regression coverage."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from networkforge.nm_backend import LifecycleError
from networkforge.radio_coordinator import RadioCoordinator, dedicated
from networkforge.radio_discovery import RadioIdentity
from networkforge.radio_inventory import Observation, Selector, capabilities, inventory

STA = "02:00:00:00:00:01"
AP = "02:00:00:00:00:02"


def test_usb_identity(tmp_path):
    net = tmp_path / "net"
    iface = net / "wifi0"
    iface.mkdir(parents=True)
    usb = tmp_path / "1-1"
    device = usb / "1-1:1.0"
    device.mkdir(parents=True)
    phy = tmp_path / "phy0"
    phy.mkdir()
    (phy / "device").symlink_to(device)
    (iface / "phy80211").symlink_to(phy)
    (iface / "address").write_text(AP)
    for key, value in {"idVendor": "abcd", "idProduct": "1234", "serial": "sample"}.items():
        (usb / key).write_text(value)

    def read(args):
        return {
            "-P": "Permanent address: " + STA,
            "-i": "driver: test\nfirmware-version: synthetic",
            "-g": "/device/1",
        }[args[1]]

    selector = Selector(usb="abcd:1234", serial="sample")
    row = selector.resolve(inventory(net, read))
    assert row.runtime == AP and row.permanent == STA
    assert row.driver == "test" and row.firmware == "synthetic" and row.nm_path == "/device/1"
    iface.rename(net / "renamed")
    assert selector.resolve(inventory(net, read)).radio.name == "renamed"
    (usb / "serial").unlink()
    rows = inventory(net, read)
    with pytest.raises(LifecycleError):
        selector.resolve(rows)
    port = Selector(usb=row.usb, port=row.port)
    assert port.confidence() == "port" and port.resolve(rows).serial == ""
    for bad in [
        Selector(usb=row.usb),
        Selector(permanent=STA, driver="changed"),
        Selector(permanent="garbage"),
    ]:
        with pytest.raises(LifecycleError):
            bad.resolve(rows)
    (usb / "idVendor").write_text("bad")
    assert not inventory(net, read)[0].usb


def test_identity_ambiguity():
    row = Observation(RadioIdentity("a", "phy0", "dev"), STA)
    for rows in ((), (row, replace(row, radio=RadioIdentity("b", "phy1", "other")))):
        with pytest.raises(LifecycleError):
            Selector(permanent=STA).resolve(rows)


def test_advertisements():
    radio = RadioIdentity("a", "/sys/phy0", "dev")
    report = capabilities(
        radio,
        lambda _: (
            """Supported interface modes:
 * managed
 * AP
 * P2P-client
 * monitor
 Supported Ciphers:
 * CCMP-128
 Frequencies:
 * 5260 MHz [52] (radar detection)
 valid interface combinations:
 * #{ managed } <= 1, #{ AP } <= 1,
   total <= 2, #channels <= 1"""
        ),
    )
    assert report.modes == {"managed", "AP", "P2P-client", "monitor"}
    assert report.channels == ((5260, 52, "(radar detection)"),)
    assert report.bands == {"5"}
    assert report.limits == ((2, 1),)
    assert capabilities(radio, lambda _: "WIFI-PROPERTIES.WPA2:yes").security == {"WPA2"}
    assert report.ciphers == {"CCMP-128"}
    assert "total <= 2, #channels <= 1" in report.combinations[0]
    assert not capabilities(radio, lambda _: "").modes


def test_serialization_and_recovery(tmp_path):
    for name, mac in (("lan", AP), ("wifi", STA)):
        interface = tmp_path / name
        (interface / "phy80211").mkdir(parents=True)
        (interface / "address").write_text(mac)
    coordinator = RadioCoordinator()

    def resolve():
        return dedicated(STA, AP, tmp_path)

    def use():
        with coordinator.acquire(resolve, lambda: True) as plan:
            assert plan.lan.name == "lan"

    with coordinator.acquire(resolve, lambda: True), ThreadPoolExecutor(1) as pool:
        with pytest.raises(LifecycleError):
            pool.submit(use).result()
        with pytest.raises(LifecycleError):
            coordinator.recover(resolve, lambda: True)
    with pytest.raises(LifecycleError), coordinator.acquire(resolve, lambda: False):
        pass
    with pytest.raises(LifecycleError):
        use()
    with pytest.raises(LifecycleError):
        coordinator.recover(resolve, lambda: False)
    (tmp_path / "wifi/address").unlink()
    with pytest.raises(LifecycleError):
        coordinator.recover(resolve, lambda: True)
    (tmp_path / "wifi/address").write_text(STA)
    coordinator.recover(resolve, lambda: True)
    use()
