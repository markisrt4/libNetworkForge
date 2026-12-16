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
<address addrtype="mac" addr="00:00:00:00:00:03" vendor="Synthetic"/></host>
<host><status state="down"/><address addrtype="ipv4" addr="10.23.42.4"/></host>
<host><status state="up"/><address addrtype="ipv4" addr="192.0.2.1"/></host>
</nmaprun>"""


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(inspection.InterfaceProbe, "SYS_CLASS_NET", tmp_path)
    monkeypatch.setenv("PREFIX", str(tmp_path))
    monkeypatch.setattr(inspection, "_RESOLVED", tmp_path / "upstream")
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


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("NXDOMAIN", "nxdomain"),
        ("SERVFAIL", "servfail"),
        ("NOERROR", "no_ipv4"),
        ("REFUSED", "failed"),
    ],
)
def test_dns_outcomes(state, status, expected):
    state.update(gateways=[], dns=["192.0.2.1"])
    response = subprocess.CompletedProcess(
        [], 0, f";; ->>HEADER<<- opcode: QUERY, status: {status}, id: 1\n;; Query time: 13 msec\n"
    )
    with patch.object(subprocess, "run", return_value=response):
        report = diagnose(state, retries=1)
    probe = report["resolvers"][0]
    assert not probe["ok"] and not probe["intermittent"]
    assert [a["outcome"] for a in probe["attempts"]] == [expected] * 2
    assert probe["protocol_ms"] == 13
    assert report["health"] == "degraded"


def test_intermittent_and_upstream(state):
    state.update(gateways=[], dns=["127.0.0.53"], upstream_dns=["192.0.2.1", "127.0.0.53"])
    ping = subprocess.CompletedProcess([], 0, "reply time=1.23 ms")
    dns = subprocess.CompletedProcess(
        [], 0, ";; status: NOERROR,\ntest.invalid. 10 IN A 192.0.2.2\n;; Query time: 9 msec"
    )
    with patch.object(
        subprocess,
        "run",
        side_effect=[ping, ping, subprocess.TimeoutExpired("dig", 1), dns, dns, dns],
    ):
        report = diagnose(state, "test.invalid", "192.0.2.10", 1, retries=1, include_upstream=True)
    assert report["connectivity"] == "internet"
    assert report["health"] == "degraded"
    assert report["internet"]["protocol_ms"] == 1.23
    assert len(report["resolvers"]) == 2
    probe = report["resolvers"][0]
    assert probe["ok"] and probe["intermittent"]
    assert probe["attempts"][0]["outcome"] == "timeout"
    assert probe["answers"] == ["192.0.2.2"]
    assert probe["latency_ms"] == probe["attempts"][1]["elapsed_ms"]
    assert probe["protocol_ms"] == 9
    assert json.dumps(report)


def test_levels(state):
    state.update(dns=[], upstream_dns=["192.0.2.1"])
    with patch.object(
        subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "")
    ) as run:
        report = diagnose(state)
        run.assert_called_once()
        assert report["connectivity"] == "local"
        assert report["health"] == "healthy"
    state.update(gateways=[], defaults=[], preferred=None, addresses=[], interfaces=[], lan=None)
    assert diagnose(state)["health"] == "untested"
    with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("ping", 1)):
        assert diagnose(state, internet="192.0.2.1")["connectivity"] == "offline"
        state["warnings"] = ["Cannot inspect"]
        assert diagnose(state, internet="192.0.2.1")["connectivity"] == "untested"


@pytest.mark.parametrize("retries", [-1, 5, 1.2, True])
def test_retry_bounds(state, retries):
    with pytest.raises(ValueError):
        diagnose(state, retries=retries)


def test_selection(state):
    assert state["observed_at"].endswith("+00:00")
    assert state["lan"] == "10.23.42.1"
    links = state["interfaces"]
    addresses = state["addresses"]
    links[1].update(up=True, state="UNKNOWN")
    addresses.append({"interface": "vpn", "ip": "10.0.0.1"})
    for name, kind, ip, status in [
        ("lo", "loopback", "127.0.0.1", "UP"),
        ("docker0", "bridge", "10.0.1.1", "DOWN"),
        ("wifi", "ether", "10.0.2.1", "UP"),
    ]:
        links.append({"name": name, "kind": kind, "state": status, "up": True})
        addresses.append({"interface": name, "ip": ip})
    defaults = [{"interface": "wifi", "metric": 5}, {"interface": "lan", "metric": 20}]
    assert inspection._select(links, addresses, defaults, "10.0.0.1", vpn=True) == "10.0.0.1"
    assert inspection._select(links, addresses, defaults, "10.0.0.1", vpn=False) == "10.0.2.1"
    assert inspection._select(links, addresses, defaults, "10.23.42.1", vpn=False) == "10.23.42.1"
    links[0]["up"] = False
    assert inspection._select(links, addresses, [], None, vpn=False) == "10.0.2.1"


def test_snapshot_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(inspection, "_RESOLVED", tmp_path / "upstream")
    inspection._RESOLVED.write_text("nameserver 127.0.0.53\nnameserver 192.0.2.1\n")
    monkeypatch.setattr(inspection.InterfaceProbe, "SYS_CLASS_NET", tmp_path)
    rows = [[{"ifname": "lan", "address": "02:00:00:00:00:01"}], [], [], []]
    with (
        patch.object(inspection, "preferred_ipv4", return_value=None),
        patch.object(subprocess, "check_output", side_effect=map(json.dumps, rows)),
        patch.object(inspection, "_dns", wraps=inspection._dns) as dns,
    ):
        monkeypatch.setenv("PREFIX", str(tmp_path))
        (tmp_path / "etc").mkdir()
        (tmp_path / "etc/resolv.conf").write_text("nameserver 127.0.0.53\n")
        data = snapshot()
        assert dns.call_count == 2
    assert data["upstream_dns"] == ["192.0.2.1"]
    assert data["dns"] == ["127.0.0.53"]
    assert data["interfaces"][0]["mac"] == "02:00:00:00:00:01"


def test_identity(state, tmp_path):
    db = tmp_path / "share/nmap/nmap-mac-prefixes"
    db.parent.mkdir(parents=True)
    db.write_text("# test\n000000 Example Vendor\n020000 Wrong\n")
    state["addresses"][0]["ip"] = "10.23.42.2"
    state["interfaces"][0]["mac"] = "00:00:00:00:00:09"
    state["defaults"][0]["gateway"] = "10.23.42.3"
    xml = XML.replace(b"00:00:00:00:00:03", b"02:00:00:00:00:03")
    proc = Mock(returncode=0, communicate=AsyncMock(return_value=(xml, b"")))
    with (
        patch.object(asyncio, "create_subprocess_exec", return_value=proc),
        patch.object(local, "_lookup", side_effect=[None, "test.local"]) as lookup,
    ):
        own, gateway = asyncio.run(scan(LAN, authorized=True, reverse_dns=True, mdns=True))
    assert own["is_local"] and not own["is_gateway"]
    assert own["mac"] == "00:00:00:00:00:09" and own["vendor"] == "Example Vendor"
    assert gateway["locally_administered"] and gateway["vendor"] is None
    assert gateway["is_gateway"] and not gateway["is_local"]
    assert gateway["hostname"] == "test.local"
    assert lookup.await_count == 2


@pytest.mark.parametrize("limit", [0, 128, 257, 1.5])
def test_scan_limits(state, limit):
    with patch.object(asyncio, "create_subprocess_exec") as spawn, pytest.raises(DiscoveryError):
        asyncio.run(scan(LAN, authorized=True, max_addresses=limit))
    spawn.assert_not_called()


@pytest.mark.parametrize(
    ("mdns", "reply"), [(False, b"test.invalid.\n"), (True, b"192.0.2.1\ttest.invalid\n")]
)
def test_lookup(mdns, reply):
    proc = Mock(returncode=0, communicate=AsyncMock(return_value=(reply, b"")))
    with patch.object(asyncio, "create_subprocess_exec", return_value=proc) as spawn:
        assert asyncio.run(local._lookup("192.0.2.1", mdns, 1)) == "test.invalid"
        spawn.side_effect = FileNotFoundError
        assert asyncio.run(local._lookup("192.0.2.1", mdns, 1)) is None


def test_lookup_timeout():
    proc = Mock(returncode=None, communicate=AsyncMock(side_effect=[TimeoutError, (b"", b"")]))
    with patch.object(asyncio, "create_subprocess_exec", return_value=proc):
        assert asyncio.run(local._lookup("192.0.2.1", False, 1)) is None
    proc.kill.assert_called_once()
