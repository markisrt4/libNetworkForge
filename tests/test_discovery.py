"""Synthetic discovery and diagnostic regressions."""

import asyncio
import json
import subprocess
from ipaddress import IPv4Network
from unittest.mock import AsyncMock, Mock, patch

import pytest

from networkforge.discovery import (
    DiscoveryError,
    cli,
    diagnose,
    inspection,
    local,
    parse_hosts,
    preferred_ipv4,
    scan,
    snapshot,
)

LAN = "10.23.42.0/24"
XML = b"""<nmaprun>
<host><status state="up"/><address addrtype="ipv4" addr="10.23.42.2"/>
<hostnames><hostname name="test.invalid"/></hostnames></host>
<host><status state="up"/><address addrtype="ipv4" addr="10.23.42.2"/></host>
<host><status state="up"/><address addrtype="ipv4" addr="10.23.42.3"/>
<address addrtype="mac" addr="02:00:00:00:00:03" vendor="Synthetic"/></host>
<host><status state="down"/><address addrtype="ipv4" addr="10.23.42.4"/></host>
<host><status state="up"/><address addrtype="ipv4" addr="192.0.2.1"/></host>
</nmaprun>"""


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(inspection.InterfaceProbe, "SYS_CLASS_NET", tmp_path)
    monkeypatch.setenv("PREFIX", str(tmp_path))
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc/resolv.conf").write_text(
        "nameserver 192.0.2.1\nnameserver 192.0.2.2\nnameserver 192.0.2.1\n"
    )
    rows = [
        [
            {
                "ifname": "lan",
                "flags": ["UP"],
                "operstate": "UP",
                "link_type": "ether",
                "addr_info": [{"family": "inet", "local": "10.23.42.1", "prefixlen": 24}],
            },
            {"ifname": "vpn", "linkinfo": {"info_kind": "wireguard"}},
            {"ifname": "off", "operstate": "DOWN"},
        ],
        [
            {"dst": "default", "dev": "lan", "gateway": "10.23.42.254"},
            {"dst": "default", "table": 55, "dev": "vpn"},
        ],
        [{"priority": 10, "table": 55, "fwmark": "1"}],
        [{"dev": "lan", "dst": "10.23.42.2", "lladdr": "02:00:00:00:00:02", "state": ["STALE"]}],
    ]
    with (
        patch.object(inspection, "preferred_ipv4", return_value="10.23.42.1"),
        patch.object(subprocess, "check_output", side_effect=map(json.dumps, rows)),
    ):
        data = snapshot()
    monkeypatch.setattr(local, "snapshot", lambda: data)
    monkeypatch.setattr(cli, "snapshot", lambda: data)
    return data


def test_snapshot(state):
    assert state["addresses"][0]["subnet"] == LAN
    assert state["gateways"] == ["10.23.42.254"]
    assert state["defaults"][1]["table"] == "55"
    assert state["interfaces"][1]["kind"] == "wireguard"
    assert not state["interfaces"][2]["up"]
    assert json.loads(json.dumps(state))["rules"][0]["selectors"]["fwmark"] == "1"


def test_degraded():
    with (
        patch.object(subprocess, "check_output", side_effect=PermissionError),
        patch.object(inspection.socket, "socket", side_effect=OSError),
        patch.object(inspection.Path, "read_text", side_effect=PermissionError),
    ):
        data = snapshot()
    assert data["preferred"] is None
    assert len(data["warnings"]) == 5


def test_source():
    with patch.object(inspection.socket, "socket") as factory:
        sock = factory.return_value.__enter__.return_value
        sock.getsockname.return_value = ("192.0.2.3", 99)
        assert preferred_ipv4() == "192.0.2.3"
        sock.send.assert_not_called()


def test_secondary(state):
    success = subprocess.CompletedProcess([], 0, "192.0.2.10\n")
    with patch.object(
        subprocess,
        "run",
        side_effect=[success, success, subprocess.TimeoutExpired("dig", 1), success],
    ) as run:
        report = diagnose(state, "test.invalid", "192.0.2.3", 1)
    assert [p["ok"] for p in report["resolvers"]] == [False, True]
    assert report["resolvers"][1]["answers"] == ["192.0.2.10"]
    assert report["internet"]["ok"]
    assert "order" in report["advice"][0]
    assert all(call.kwargs["timeout"] == 1 for call in run.call_args_list)
    assert "@192.0.2.2" in run.call_args.args[0]


def test_no_tools(state):
    with patch.object(subprocess, "run", side_effect=FileNotFoundError):
        report = diagnose(state)
    assert report["internet"] is None
    assert "dig" in report["resolvers"][0]["detail"]
    assert "ping" in report["gateways"][0]["detail"]


@pytest.mark.parametrize("name", ["-bad", "a;id", "a b", ""])
def test_invalid(state, name):
    with pytest.raises(ValueError):
        diagnose(state, name)


def test_merge(state):
    devices = parse_hosts(XML, IPv4Network(LAN), state["neighbors"])
    assert len(devices) == 2
    assert devices[0]["hostname"] == "test.invalid"
    assert devices[0]["mac"] == state["neighbors"][0]["mac"]
    assert devices[1]["vendor"] == "Synthetic"
    assert devices[0]["observed_at"].endswith("+00:00")
    with pytest.raises(DiscoveryError):
        parse_hosts(b"<", IPv4Network(LAN), [])


@pytest.mark.parametrize(
    ("cidr", "authorized"),
    [(LAN, False), ("10.0.0.0/8", True), ("192.0.2.0/24", True), ("10.1.1.0/24", True)],
)
def test_scope(state, cidr, authorized):
    with patch.object(asyncio, "create_subprocess_exec") as spawn, pytest.raises(DiscoveryError):
        asyncio.run(scan(cidr, authorized=authorized))
    spawn.assert_not_called()


def test_backend(state):
    proc = Mock(returncode=0, communicate=AsyncMock(return_value=(XML, b"")))
    with patch.object(asyncio, "create_subprocess_exec", return_value=proc) as spawn:
        assert len(asyncio.run(scan(LAN, authorized=True))) == 2
        assert "-sn" in spawn.call_args.args
        proc.returncode = 1
        with pytest.raises(DiscoveryError, match="privileges"):
            asyncio.run(scan(LAN, authorized=True))
        spawn.side_effect = FileNotFoundError
        with pytest.raises(DiscoveryError, match="installation"):
            asyncio.run(scan(LAN, authorized=True))


@pytest.mark.parametrize("cancel", [True, False])
def test_cleanup(state, cancel):
    async def exercise():
        started = asyncio.Event()

        async def communicate():
            if not started.is_set():
                started.set()
                await asyncio.sleep(10)
            return b"", b""

        proc = Mock(returncode=None, communicate=communicate)
        with patch.object(asyncio, "create_subprocess_exec", return_value=proc):
            task = asyncio.create_task(scan(LAN, authorized=True, timeout=0.03))
            await asyncio.wait_for(started.wait(), 1)
            if cancel:
                task.cancel()
            with pytest.raises(asyncio.CancelledError if cancel else DiscoveryError):
                await task
            proc.kill.assert_called_once()

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "command",
    [
        "status",
        "interfaces",
        "addresses",
        "routes",
        "gateways",
        "dns",
        "neighbors",
        "diagnose",
        "scan",
    ],
)
def test_cli(state, command, capsys):
    with (
        patch(
            "sys.argv",
            ["networkforge-discover", command, "--json", *([LAN] if command == "scan" else [])],
        ),
        patch.object(subprocess, "run", side_effect=PermissionError),
    ):
        assert cli.main() == (2 if command == "scan" else 0)
    assert json.loads(capsys.readouterr().out)
