"""Regression coverage for upstream wireless discovery."""

from pathlib import Path

import pytest

from networkforge.nm_backend import LifecycleError
from networkforge.upstream_wifi import NearbyNetwork, UpstreamAdapter, parse_scan, scan_upstream


def test_scan_deduplicates_and_preserves_escaped_names() -> None:
    """Keep the strongest matching network and distinct security modes."""
    assert parse_scan("Cafe\\:Guest:30:WPA2\nCafe\\:Guest:90:WPA2\nCafe\\:Guest:80:--\n:50:--") == [
        NearbyNetwork("Cafe:Guest", 90, "WPA2"),
        NearbyNetwork("Cafe:Guest", 80, "--"),
    ]


@pytest.mark.parametrize("row", ["bad", "Cafe:101:WPA2", "Cafe:-1:WPA2", "Cafe:xx:WPA2"])
def test_invalid_scan(row: str) -> None:
    """Reject malformed observations."""
    with pytest.raises(LifecycleError):
        parse_scan(row)


def test_scan_only_authorized_radio(tmp_path: Path) -> None:
    """Require distinct hardware and refuse to scan after identity changes."""
    adapter = UpstreamAdapter("wan0", "02:00:00:00:00:01", "lan0", "02:00:00:00:00:02")
    for name, mac in ((adapter.interface, adapter.mac), (adapter.lan_interface, adapter.lan_mac)):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "address").write_text(mac, encoding="utf-8")
        (directory / "phy80211").mkdir()
    calls: list[list[str]] = []

    def run(args: list[str]) -> str:
        calls.append(args)
        return "Cafe:80:WPA2"

    assert scan_upstream(adapter, run, tmp_path) == [NearbyNetwork("Cafe", 80, "WPA2")]
    assert calls[0][-4:] == ["ifname", "wan0", "--rescan", "yes"]
    (tmp_path / "wan0" / "address").write_text(adapter.lan_mac, encoding="utf-8")
    with pytest.raises(LifecycleError):
        scan_upstream(adapter, run, tmp_path)
    assert len(calls) == 1
