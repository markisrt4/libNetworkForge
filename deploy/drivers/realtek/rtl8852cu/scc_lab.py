"""SCC lab preflight and measurements. Only trial.py supplies the command adapter."""

import importlib
import json
import re
import subprocess
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from ipaddress import IPv4Address, IPv4Interface
from typing import Any
from uuid import UUID, uuid4

lab: Any = None
State = dict[str, str]


def event(stage: str, **values: object) -> None:
    print(json.dumps({"stage": stage, **values}, sort_keys=True), flush=True)


def parse(args: list[str]) -> State:
    lab.require(
        len(args) in (2, 3, 4),
        "Expected scan|station|dual|control primary|secondary [profile UUID] [test IPv4]",
    )
    stage, side, *rest = args
    lab.require(
        stage in ("scan", "station", "dual", "control") and side in ("primary", "secondary"),
        "Invalid test or assignment",
    )
    lab.require(
        (stage == "scan" and len(rest) <= 1)
        or (stage in ("station", "control") and len(rest) == 1)
        or (stage == "dual" and len(rest) == 2),
        "Specify a profile for station and a profile plus off-subnet IPv4 for dual",
    )
    lab.require(stage != "control" or side == "primary", "Control requires primary")
    uid = str(UUID(rest[0])) if rest else ""
    sta, ap = (lab.AP, lab.STA) if side == "primary" else (lab.STA, lab.AP)
    state = {"stage": stage, "sta_dev": sta, "ap_dev": ap, "original_sta": uid}
    if stage == "dual":
        ip = IPv4Address(rest[1])
        lab.require(ip.is_global and not ip.is_multicast, "Use a public IPv4 test server")
        state["test_ip"] = str(ip)
    return state


def validate(s: State) -> None:
    dev = s["management"]
    lab.require(
        lab.field(dev, "GENERAL.TYPE") == "ethernet"
        and (lab.NET / dev / "carrier").read_text().strip() == "1",
        "Ethernet carrier required",
    )
    lab.require(
        str(UUID(s["management_uuid"])) == s["management_uuid"]
        and str(UUID(s["original_ap"])) == s["original_ap"],
        "Missing management or AP profile",
    )
    owners = set(lab.run("nmcli", "-g", "UUID", "con", "show", "--active").splitlines())
    if (lab.NET / "lo").exists():
        owners.discard(lab.active("lo"))
    lab.require(
        owners == {s["management_uuid"], s["original_ap"]},
        "Unexpected active connection",
    )
    siblings = [
        item
        for item in lab.NET.iterdir()
        if (item / "device/driver/module").resolve().name == "8852cu"
    ]
    lab.require(
        siblings == [lab.NET / lab.AP],
        "Expected exactly one Realtek interface on the installed module",
    )
    lab.require(
        lab.run("systemctl", "is-active", "impact-radio.service", optional=True) != "active",
        "Radio broker active",
    )
    lab.require(s["original_sta"] not in owners, "Choose an inactive station profile")
    if "test_ip" in s:
        lab.require(
            s["test_ip"] not in (s["local"], s["peer"], s["gateway"]),
            "Management address cannot be tested",
        )
        path = lab.route(s["test_ip"])
        lab.require(
            path.get("dev") == dev
            and path.get("gateway") == s["gateway"]
            and not lab.run("ip", "-4", "route", "show", "exact", s["test_ip"] + "/32"),
            "Test address must use Ethernet default without a host route",
        )


def guard(s: State) -> None:
    lab.management(s)
    lab.require(
        lab.run("systemctl", "is-active", s["unit"] + ".timer") == "active", "Rollback timer lost"
    )
    if s.get("stage") == "control":
        lab.require(lab.roles(1), "Expected standard driver")
        lab.owned_interfaces(s, (lab.AP,))
        return
    lab.require(lab.roles(2), "Expected two-interface trial driver")
    phys = set()
    for dev in (lab.AP, lab.STA):
        base = lab.NET / dev
        lab.require(
            str((base / "device").resolve(strict=True)) == s["usb"], "Unexpected USB device"
        )
        phys.add((base / "phy80211").resolve(strict=True))
    lab.require(len(phys) == 1, "Trial interfaces must share one PHY")


def ready(s: State) -> None:
    devices = (lab.AP,) if s.get("stage") == "control" else (lab.AP, lab.STA)
    count = len(devices)
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        time.sleep(1)
        if not lab.roles(count) or not all(
            (lab.NET / d / "phy80211").exists() for d in devices
        ):
            continue
        guard(s)
        if lab.active(lab.AP) == s["original_ap"]:
            lab.run("nmcli", "con", "down", "uuid", s["original_ap"])
            continue
        if all(
            lab.run("nmcli", "-g", "GENERAL.STATE", "dev", "show", dev, optional=True).startswith(
                "30"
            )
            for dev in devices
        ):
            return
    raise RuntimeError("Timed out waiting for both NetworkManager devices")


def last_scan(dev: str) -> int:
    """Read NetworkManager's monotonic timestamp of the last completed scan."""
    db = importlib.import_module("dbus")
    try:
        bus = db.SystemBus()
        service = "org.freedesktop.NetworkManager"
        manager = db.Interface(bus.get_object(service, "/org/freedesktop/NetworkManager"), service)
        path = manager.GetDeviceByIpIface(dev, timeout=4)
        props = db.Interface(bus.get_object(service, path), "org.freedesktop.DBus.Properties")
        return int(props.Get(service + ".Device.Wireless", "LastScan", timeout=4))
    except db.DBusException:
        raise RuntimeError("Cannot inspect scan completion") from None


def fresh_scan(s: State, dev: str) -> bool:
    before = last_scan(dev)
    lab.run("nmcli", "dev", "wifi", "rescan", "ifname", dev)
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        guard(s)
        if last_scan(dev) > before:
            return True
        time.sleep(1)
    return False


def scan(s: State, dev: str) -> list[int]:
    guard(s)
    lab.require(lab.active(dev) in ("", "--"), "Scan device already in use")
    if not fresh_scan(s, dev):
        event("scan", device=dev, completed=False)
        return []
    output = lab.run(
        "nmcli",
        "--escape",
        "no",
        "-t",
        "-f",
        "CHAN,SSID",
        "dev",
        "wifi",
        "list",
        "ifname",
        dev,
        "--rescan",
        "no",
    )
    rows = [line.partition(":") for line in output.splitlines()]
    lab.require(all(sep and ch.isdecimal() for ch, sep, _ in rows), "Malformed scan result")
    guard(s)
    lab.require(
        all(
            lab.active(d) in ("", "--")
            for d in ((lab.AP,) if s.get("stage") == "control" else (lab.AP, lab.STA))
        ),
        "Unexpected activation during scan",
    )
    channels: list[int] = []
    result: dict[str, object] = {"device": dev, "networks": len(rows), "completed": True}
    if s["original_sta"]:
        db = importlib.import_module("dbus")
        try:
            ssid = bytes(lab.profile(s["original_sta"]).GetSettings(timeout=4)[lab.WIFI]["ssid"])
        except db.DBusException:
            raise RuntimeError("Cannot inspect station profile") from None
        channels = sorted({int(ch) for ch, _, name in rows if name.encode() == ssid})
        result["matching_channels"] = channels
    event("scan", **result)
    return channels


def activate(s: State, role: str) -> None:
    dev = s[role + "_dev"]
    guard(s)
    lab.require(lab.active(dev) in ("", "--"), "Unexpected active profile")
    lab.temporary(s, role, True)
    event("activating", role=role, device=dev)
    started = time.time()
    try:
        lab.up(s[role], dev)
    except RuntimeError:
        reason = lab.run("nmcli", "-g", "GENERAL.REASON", "device", "show", dev, optional=True)
        code = re.match(r"[0-9]+", reason)
        event("activation_failed", device=dev, reason_code=code[0] if code else "unknown")
        activation_history(dev, started)
        raise
    guard(s)
    lab.require(lab.active(dev) == s[role], "Unexpected profile after activation")


def activation_history(dev: str, started: float) -> None:
    """Report only structured NetworkManager state transitions."""
    try:
        output = lab.run(
            "journalctl",
            "-u",
            "NetworkManager",
            "-b",
            "--no-pager",
            "-o",
            "cat",
            "--since",
            f"@{started:.6f}",
            "--until",
            f"@{time.time():.6f}",
        )
    except (RuntimeError, OSError, subprocess.SubprocessError):
        event("activation_history", device=dev, available=False)
        return
    pattern = re.compile(
        r"device \(" + re.escape(dev) + r"\): "
        r"(state change|supplicant interface state): ([a-z-]+) -> ([a-z-]+)"
        r"(?: \(reason '([a-z-]+)')?"
    )
    for line in output.splitlines():
        match = pattern.search(line)
        if match:
            kind, previous, current, reason = match.groups()
            event(
                "activation_transition",
                device=dev,
                kind=kind,
                previous=previous,
                current=current,
                reason=reason,
            )


def verify_role(dev: str, mode: str) -> None:
    info = lab.run("iw", "dev", dev, "info")
    lab.require(
        re.search(r"^\s*type\s+" + mode + r"\s*$", info, re.MULTILINE), "Radio role mismatch"
    )
    if mode == "managed":
        lab.require(
            lab.run("iw", "dev", dev, "link").startswith("Connected to "), "Station not associated"
        )


def status(s: State) -> None:
    guard(s)
    sta, ap = s["sta_dev"], s["ap_dev"]
    lab.require(lab.active(sta) == s["sta"], "Station profile lost")
    verify_role(sta, "managed")
    if s["stage"] == "station":
        lab.require(lab.active(ap) in ("", "--"), "Other interface active in station-only trial")
    band, ch = lab.channel(sta)
    addr = IPv4Interface(lab.field(sta, "IP4.ADDRESS"))
    lab.require(
        str(addr.ip) != s["local"]
        and not addr.network.overlaps(IPv4Interface(s["address"]).network),
        "Address conflict",
    )
    lab.require(lab.route(lab.PROBE).get("dev") == s["management"], "Ethernet default lost")
    event("station", device=sta, band=band, channel=ch, ipv4=True)
    if s["stage"] == "dual":
        lab.require(
            lab.active(ap) == s["ap"]
            and lab.field(ap, "IP4.ADDRESS") == s["address"]
            and lab.channel(ap) == (band, ch),
            "AP profile, address or channel mismatch",
        )
        verify_role(ap, "AP")
        client = IPv4Interface(s["address"]).network.broadcast_address - 1
        lab.require(
            lab.route(s["test_ip"]).get("dev") == sta
            and lab.route(s["test_ip"], "from", str(client), "iif", ap).get("dev") == sta,
            "Test host lookup missed station",
        )
        counters = {
            key: int((lab.NET / sta / "statistics" / key).read_text())
            for key in ("rx_bytes", "tx_bytes")
        }
        event("dual", ap=ap, station=sta, channel=ch, host_route=True, **counters)


def regulatory_summary() -> None:
    """Emit regulatory flags without raw radio identifiers."""
    try:
        output = lab.run("iw", "reg", "get")
    except (RuntimeError, OSError, subprocess.SubprocessError):
        event("regulatory", available=False)
        return
    event(
        "regulatory",
        available=True,
        dfs_rules=sum("DFS" in line and "(" in line for line in output.splitlines()),
        no_ir_rules=sum("NO-IR" in line for line in output.splitlines()),
    )


def execute(s: State) -> None:
    ready(s)
    sta = s["sta_dev"]
    regulatory_summary()
    if s["stage"] == "scan":
        scan(s, sta)
        lab.restore(s)
        return
    with kernel_stage("station_discovery"):
        for attempt in range(1, 4):
            channels = scan(s, sta)
            event("discovery", attempt=attempt, visible=bool(channels))
            if channels:
                break
            time.sleep(3)
        else:
            raise RuntimeError("Target network not visible after three scans")
        if s["stage"] == "dual":
            lab.require(
                any(ch in (*range(1, 12), 36, 40, 44, 48) for ch in channels),
                "No supported non-DFS channel for concurrent trial",
            )
    with kernel_stage("station_association"):
        activate(s, "sta")
    band, ch = lab.channel(sta)
    s.update(band=band, channel=str(ch))
    if s["stage"] == "dual":
        lab.require(ch in (*range(1, 12), 36, 40, 44, 48), "Unsupported concurrent channel")
        addr = IPv4Interface(lab.field(sta, "IP4.ADDRESS"))
        lab.require(
            IPv4Address(s["gateway"]) in addr.network
            and str(addr.ip) != s["local"]
            and not addr.network.overlaps(IPv4Interface(s["address"]).network),
            "Dual trial needs the same router as Ethernet and a separate AP subnet",
        )
        verify_role(sta, "managed")
        with kernel_stage("ap_activation"):
            activate(s, "ap")
        lab.require(
            lab.active(sta) == s["sta"]
            and lab.channel(sta) == lab.channel(s["ap_dev"]) == (band, ch),
            "Station lost or AP changed channel",
        )
        lab.run(
            "ip",
            "-4",
            "route",
            "add",
            s["test_ip"] + "/32",
            "via",
            s["gateway"],
            "dev",
            sta,
            "src",
            str(addr.ip),
        )
    status(s)


def preflight(ssh: str, wired: dict[str, str] | None = None) -> dict[str, str]:
    lab.require(len(ssh.split()) == 4, "Pass the current SSH_CONNECTION from the management login")
    peer, _, local, _ = ssh.split()
    dev = "eth0" if wired else lab.MGMT
    allowed = {"wifi", "802-11-wireless", "loopback"}
    if wired:
        allowed.update(("ethernet", "802-3-ethernet"))
    lab.require(
        not lab.run(
            "systemctl", "list-timers", "impact-wifi-rollback.timer", "--no-legend"
        ).strip(),
        "Previous rollback timer active",
    )
    lab.require(
        set(lab.run("nmcli", "-g", "TYPE", "con", "show", "--active").splitlines()) <= allowed,
        "Unexpected active connection type. Use the dedicated lab configuration.",
    )
    lab.require(
        lab.roles(1) and not (lab.NET / lab.STA).exists(),
        "Expected original single-interface module",
    )
    lab.require(
        (lab.NET / lab.AP / "device/driver/module").resolve().name == "8852cu"
        and (
            wired is not None
            or (lab.NET / lab.MGMT / "phy80211").resolve(strict=True)
            != (lab.NET / lab.AP / "phy80211").resolve(strict=True)
        ),
        "Radio mismatch",
    )
    rules = json.loads(lab.run("ip", "-j", "-4", "rule"))
    lab.require(
        [r["priority"] for r in rules] == [0, 32766, 32767]
        and [r["table"] for r in rules] == ["local", "main", "default"],
        "Policy routing present",
    )
    defaults = json.loads(lab.run("ip", "-j", "-4", "route", "show", "default"))
    lab.require(
        len(defaults) == 1 and defaults[0]["dev"] == dev and defaults[0].get("metric", 0) > 1,
        "Expected one management default route",
    )
    lab.require(
        lab.run("systemctl", "is-active", "impact-radio.service", optional=True) != "active",
        "Stop trial planning while the production radio broker is active",
    )
    s = {
        "peer": str(IPv4Address(peer)),
        "local": str(IPv4Address(local)),
        "original_ap": lab.active(lab.AP),
        "original_sta": wired["original_sta"] if wired else lab.active(lab.MGMT),
        "gateway": str(IPv4Address(defaults[0]["gateway"])),
        "metric": str(int(defaults[0]["metric"])),
        "ap": str(uuid4()),
        "sta": str(uuid4()),
        "usb": str((lab.NET / lab.AP / "device").resolve(strict=True)),
        "address": lab.field(lab.AP, "IP4.ADDRESS"),
        "unit": "impact-scc-" + uuid4().hex[:10],
    }
    if wired:
        s.update(wired, management=dev, management_uuid=lab.active(dev))
        validate(s)
    else:
        link = lab.run("iw", "dev", lab.MGMT, "link")
        band, ch = lab.channel(lab.MGMT)
        s.update(band=band, channel=str(ch), bssid=link.split()[2])
        lab.require(
            re.fullmatch(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", s["bssid"]),
            "Invalid upstream BSSID",
        )
    IPv4Interface(s["address"])
    lab.management(s)
    lab.require(lab.field(dev, "IP4.GATEWAY") == s["gateway"], "Unexpected management gateway")
    for role in ("ap", "sta"):
        if role == "sta" and s.get("stage") == "scan" and not s["original_sta"]:
            continue
        lab.temporary(s, role, False)
    return s


def quiesce(s: State) -> None:
    """Require the baseline to finish deactivation before driver removal."""
    for _ in range(15):
        lab.management(s)
        lab.require(
            lab.run("systemctl", "is-active", s["unit"] + ".timer") == "active",
            "Rollback timer lost",
        )
        lab.require(
            str((lab.NET / lab.AP / "device").resolve(strict=True)) == s["usb"] and lab.roles(1),
            "Baseline radio changed",
        )
        if lab.field(lab.AP, "GENERAL.STATE").startswith("30") and lab.active(lab.AP) in ("", "--"):
            return
        time.sleep(1)
    raise RuntimeError("AP did not finish deactivation")


def wireless_status(s: State) -> None:
    lab.require(
        lab.active(lab.STA) == s["sta"]
        and lab.active(lab.AP) == s["ap"]
        and lab.field(lab.AP, "IP4.ADDRESS") == s["address"],
        "Trial profile mismatch",
    )
    lab.require(
        lab.channel(lab.AP) == lab.channel(lab.STA) == (s["band"], int(s["channel"])),
        "Channel mismatch",
    )
    lab.require(lab.route(lab.PROBE).get("dev") == lab.STA, "Default path is not the trial client")
    lan = IPv4Interface(s["address"])
    client = lan.network.broadcast_address - 1
    lab.require(
        lab.route(lab.PROBE, "from", str(client), "iif", lab.AP).get("dev") == lab.STA,
        "Forwarding lookup mismatch",
    )
    print(
        "SSH via",
        lab.MGMT,
        "| AP and client channel",
        s["channel"],
        "| IPv4 default and forwarded lookup via",
        lab.STA,
    )
    print(lab.run("ip", "-s", "link", "show", "dev", lab.STA))


@contextmanager
def kernel_stage(name: str) -> Iterator[None]:
    """Collect a bounded journal interval without emitting raw messages."""
    start = time.time()
    try:
        yield
    finally:
        try:
            output = lab.run(
                "journalctl",
                "-k",
                "-b",
                "--no-pager",
                "-o",
                "cat",
                "--since",
                f"@{start:.6f}",
                "--until",
                f"@{time.time():.6f}",
            )
            summarize(output.splitlines(), name)
        except (RuntimeError, OSError, subprocess.SubprocessError):
            event("kernel", interval=name, available=False)


def summarize(lines: Iterable[str], interval: str | None = None) -> None:
    """Emit counts only. Never forward kernel paths, commands, SSIDs or station identifiers."""
    counts = {
        "kernel_lines": 0,
        "standard_role_stop": 0,
        "trial_role_stop": 0,
        "other_role_stop": 0,
        "superspeed_resets": 0,
        "rf_errors": 0,
        "kernel_faults": 0,
    }
    for line in lines:
        counts["kernel_lines"] += 1
        if "WARNING: CPU:" in line and "phl_role.c:1975" in line:
            build = (
                "trial"
                if "/impact-scc." in line
                else "standard"
                if "/dkms/rtl8852cu/" in line
                else "other"
            )
            counts[build + "_role_stop"] += 1
        if "reset SuperSpeed" in line:
            counts["superspeed_resets"] += 1
        if "halrf_write_fwofld_trigger return fail" in line or "halbb_read_rf_reg_8852c_a" in line:
            counts["rf_errors"] += 1
        if re.search(r"Kernel panic|BUG:|Oops:|hung task", line):
            counts["kernel_faults"] += 1
    if interval is None:
        event("kernel", **counts)
    else:
        event("kernel", interval=interval, available=True, **counts)


if __name__ == "__main__":
    import sys

    summarize(sys.stdin)
