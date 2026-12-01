"""Regression checks for the protected router boot dependency graph."""

from configparser import ConfigParser
from pathlib import Path

UNITS = Path(__file__).resolve().parents[1] / "deploy/systemd"


def read_unit(name: str) -> ConfigParser:
    parser = ConfigParser(interpolation=None)
    with (UNITS / name).open(encoding="utf-8") as stream:
        parser.read_file(stream)
    return parser


def test_guard_precedes_networkmanager() -> None:
    guard = read_unit("networkforge-vpn-guard.service")
    assert guard["Unit"]["DefaultDependencies"] == "no"
    assert "NetworkManager.service" in guard["Unit"]["Before"].split()
    assert "nftables.service" in guard["Unit"]["After"].split()
    assert "NetworkManager.service" in guard["Install"]["RequiredBy"].split()
    assert guard["Service"]["Type"] == "oneshot"
    assert guard["Service"]["RemainAfterExit"] == "yes"
    assert " boot-guard " in guard["Service"]["ExecStart"]
    assert not guard["Service"]["ExecStart"].startswith("-")


def test_supervisor_requires_guard() -> None:
    vpn = read_unit("networkforge-vpn.service")
    for dependency in ("NetworkManager.service", "networkforge-vpn-guard.service"):
        assert dependency in vpn["Unit"]["Requires"].split()
        assert dependency in vpn["Unit"]["After"].split()
    assert "networkforge-router.service" in vpn["Unit"]["Conflicts"].split()
    assert " supervise " in vpn["Service"]["ExecStart"]
