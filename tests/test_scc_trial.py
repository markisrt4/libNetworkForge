"""Lab trial tests. Never execute target commands or access the system bus."""

import sys
from itertools import count
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy/drivers/realtek/rtl8852cu"))
import trial


@pytest.fixture
def lab(tmp_path, monkeypatch):
    for name, path in (("RUN", tmp_path), ("STATE", tmp_path / "state"), ("NET", tmp_path / "net")):
        monkeypatch.setattr(trial, name, path)
    for iface in (trial.AP, trial.STA):
        node = trial.NET / iface
        node.mkdir(parents=True)
        (node / "phy80211").symlink_to(tmp_path)
        (node / "device").symlink_to(tmp_path)
    (tmp_path / "driver").mkdir()
    (tmp_path / "driver/module").symlink_to(tmp_path / "8852cu")
    clock = count()
    monkeypatch.setattr(trial.time, "sleep", lambda _: None)
    monkeypatch.setattr(trial.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(trial, "ap_autoconnect", lambda: "yes")
    monkeypatch.setattr(
        trial,
        "run",
        Mock(
            side_effect=lambda *args, **kwargs: (
                "active" if args[0] == "systemctl" else "30 (disconnected)"
            )
        ),
    )
    monkeypatch.setattr(trial, "active", Mock(return_value=""))
    monkeypatch.setattr(trial, "temporary", Mock())
    monkeypatch.setattr(trial, "roles", lambda n: True)
    monkeypatch.setattr(trial, "management", Mock())
    monkeypatch.setattr(trial, "field", lambda dev, key: "192.0.2.4/24")
    return {
        "unit": "fixture",
        "usb": str(tmp_path),
        "original_ap": "old",
        "sta": "new-sta",
        "ap": "new-ap",
        "metric": "600",
        "local": "192.0.2.2",
        "gateway": "192.0.2.1",
        "address": "192.0.2.4/24",
    }


def test_timer_precedes_changes(lab, monkeypatch):
    trial.active.side_effect = ["old", "", "", ""]
    monkeypatch.setattr(trial, "check", Mock())
    trial.start(lab, [])
    calls = [item.args for item in trial.run.call_args_list]
    assert calls[0][0] == "systemd-run" and "--on-active=15min" in calls[0]
    assert calls[1] == ("systemctl", "is-active", "fixture.timer")
    assert calls[2] == ("nmcli", "con", "down", "uuid", "old")
    assert calls[-1][-6:] == ("dev", "wlan2", "src", "192.0.2.4", "metric", "599")
    assert trial.STATE.exists()


def test_no_timer_no_mutations(lab):
    trial.run.side_effect = RuntimeError("timer")
    with pytest.raises(RuntimeError, match="timer"):
        trial.start(lab, [])
    assert not trial.STATE.exists()
    assert trial.run.call_count == 1


def test_activation_failure_restores(lab, monkeypatch):
    trial.active.side_effect = ["old", "", ""]
    trial.temporary.side_effect = RuntimeError("activation")
    rollback = Mock()
    monkeypatch.setattr(trial, "restore", rollback)
    with pytest.raises(RuntimeError, match="activation"):
        trial.start(lab, [])
    rollback.assert_called_once_with(lab)


def test_restore_retries_and_preserves_others(lab, monkeypatch):
    trial.STATE.write_text("{}")
    trial.active.side_effect = ["", "", "old"]
    activate = Mock(side_effect=[RuntimeError("not ready"), None])
    monkeypatch.setattr(trial, "up", activate)
    trial.run.side_effect = ["impact-lab-new-ap", "", "other", "old", ""]
    trial.restore(lab)
    assert activate.call_count == 2
    assert not trial.STATE.exists()
    assert [c.args[-1] for c in trial.run.call_args_list if "delete" in c.args] == ["new-ap"]


@pytest.mark.parametrize("ch,freq,band", [(3, 2422, "bg"), (36, 5180, "a")])
def test_channel(monkeypatch, ch, freq, band):
    monkeypatch.setattr(trial, "run", lambda *args: f"channel {ch} ({freq} MHz)")
    assert trial.channel("test") == (band, ch)


def test_reject_ssh_over_ap(monkeypatch):
    monkeypatch.setattr(trial, "route", lambda host: {"dev": "wlan1"})
    with pytest.raises(RuntimeError, match="SSH"):
        trial.management({"peer": "192.0.2.3"})


@pytest.mark.parametrize("role", ["ap", "sta"])
def test_transient_profile_settings(monkeypatch, lab, role):
    db = Mock()
    db.UInt32 = db.Int64 = int
    db.Boolean = bool
    db.ByteArray = bytes
    db.Dictionary.side_effect = lambda obj, signature: obj
    original = Mock()
    original.GetSecrets.return_value = {trial.SEC: {"psk": "sample-only"}}
    original.GetSettings.return_value = {
        "connection": {"autoconnect": True},
        trial.WIFI: {"mode": "ap" if role == "ap" else "infrastructure"},
        trial.SEC: {"key-mgmt": "wpa-psk"},
        "ipv4": {"method": "shared" if role == "ap" else "auto"},
    }
    lab.update(original_sta="original", channel="3", band="bg", bssid="02:00:00:00:00:01")
    monkeypatch.setattr(trial, "profile", lambda uid: original)
    monkeypatch.setattr(trial.importlib, "import_module", lambda name: db)
    trial._temporary(lab, role, True)
    data = db.Interface.return_value.AddConnectionUnsaved.call_args.args[0]
    assert data["connection"]["uuid"] == lab[role]
    assert not data["connection"]["autoconnect"]
    assert data[trial.WIFI]["channel"] == 3
    assert "sample-only" not in str(lab)
    if role == "sta":
        assert data["ipv4"]["never-default"] and data["ipv4"]["route-metric"] == 700
    original.Update.assert_not_called()


@pytest.fixture
def wired():
    return trial.lab_helper()


@pytest.mark.parametrize(
    "args",
    [
        ["station", "primary"],
        ["scan", "wrong"],
        ["station", "primary", "not-a-profile"],
        ["dual", "secondary", "00000000-0000-0000-0000-000000000001", "127.0.0.1"],
        ["dual", "primary", "00000000-0000-0000-0000-000000000001", "224.0.0.1"],
    ],
)
def test_wired_rejects_invalid_input(wired, args):
    with pytest.raises((ValueError, RuntimeError)):
        wired.parse(args)


def test_wired_preflight_without_edimax(wired, tmp_path, monkeypatch):
    import json
    from uuid import uuid4

    net = tmp_path / "net"
    (net / "eth0").mkdir(parents=True)
    (net / "eth0/carrier").write_text("1")
    (net / "wlan1/device/driver").mkdir(parents=True)
    (net / "wlan1/device/driver/module").symlink_to(tmp_path / "8852cu")
    monkeypatch.setattr(trial, "NET", net)
    ids = {"eth0": str(uuid4()), "wlan1": str(uuid4())}

    def run(*args, **kwargs):
        if args[0] == "ip":
            if "rule" in args:
                return json.dumps(
                    [
                        {"priority": n, "table": t}
                        for n, t in ((0, "local"), (32766, "main"), (32767, "default"))
                    ]
                )
            return '[{"dev":"eth0","gateway":"192.0.2.1","metric":100}]'
        if args[0] == "nmcli":
            return "ethernet\nwifi" if "TYPE" in args else "\n".join(ids.values())
        assert args[0] == "systemctl"
        return ""

    monkeypatch.setattr(trial, "run", run)
    monkeypatch.setattr(trial, "roles", lambda n: n == 1)
    monkeypatch.setattr(trial, "active", ids.__getitem__)
    monkeypatch.setattr(
        trial,
        "field",
        lambda d, k: {
            "GENERAL.TYPE": "ethernet",
            "IP4.GATEWAY": "192.0.2.1",
            "IP4.ADDRESS": "198.51.100.1/24",
        }[k],
    )
    monkeypatch.setattr(trial, "temporary", Mock())
    path = {"dev": "eth0", "prefsrc": "192.0.2.2"}
    monkeypatch.setattr(trial, "route", lambda peer: path)
    args = ("192.0.2.3 4000 192.0.2.2 22", wired.parse(["scan", "primary"]))
    state = trial.preflight(*args)
    assert state["management"] == "eth0"
    trial.temporary.assert_called_once_with(state, "ap", False)
    path["dev"] = "wlan1"
    with pytest.raises(RuntimeError, match="SSH"):
        trial.preflight(*args)
    path["dev"] = "eth0"
    (net / "eth0/carrier").write_text("0")
    with pytest.raises(RuntimeError, match="carrier"):
        trial.preflight(*args)


@pytest.mark.parametrize(
    "side,sta,ap", [("primary", "wlan1", "wlan2"), ("secondary", "wlan2", "wlan1")]
)
@pytest.mark.parametrize("stage", ["station", "dual"])
def test_wired_roles(lab, wired, monkeypatch, side, sta, ap, stage):
    from uuid import uuid4

    args = [stage, side, str(uuid4())]
    if stage == "dual":
        args.append("93.184.216.34")
    lab.update(wired.parse(args), management="eth0", address="198.51.100.1/24")
    owners = {}
    trial.active.side_effect = lambda dev: owners.get(dev, "")
    monkeypatch.setattr(trial, "up", lambda uid, dev: owners.update({dev: uid}))
    monkeypatch.setattr(trial, "channel", lambda dev: ("a", 36))
    monkeypatch.setattr(
        trial, "field", lambda dev, key: lab["address"] if dev == ap else "192.0.2.5/24"
    )
    monkeypatch.setattr(
        trial, "route", lambda ip, *a: {"dev": "eth0" if ip == trial.PROBE else sta}
    )

    def run(*args, **kwargs):
        if args[0] == "iw":
            if args[-1] == "link":
                return "Connected to synthetic"
            return "type managed" if args[2] == sta else "type AP"
        return "active" if args[0] == "systemctl" else "30"

    trial.run.side_effect = run
    stats = trial.NET / sta / "statistics"
    stats.mkdir()
    for key in ("rx_bytes", "tx_bytes"):
        (stats / key).write_text("123")
    monkeypatch.setattr(wired, "scan", Mock(return_value=[36]))
    wired.execute(lab)
    assert owners[sta] == lab["sta"]
    routes = [c.args for c in trial.run.call_args_list if c.args[0] == "ip"]
    if stage == "dual":
        assert owners[ap] == lab["ap"]
        assert routes == [
            (
                "ip",
                "-4",
                "route",
                "add",
                args[-1] + "/32",
                "via",
                lab["gateway"],
                "dev",
                sta,
                "src",
                "192.0.2.5",
            )
        ]
        monkeypatch.setattr(trial, "channel", lambda dev: ("a", 36 if dev == sta else 40))
        with pytest.raises(RuntimeError, match="channel"):
            wired.status(lab)
    else:
        assert ap not in owners and not routes


def test_wired_scan_sanitized(lab, wired, monkeypatch, capsys):
    lab.update(wired.parse(["scan", "secondary"]), management="eth0")
    rollback = Mock()
    monkeypatch.setattr(trial, "restore", rollback)
    monkeypatch.setattr(wired, "fresh_scan", Mock(return_value=True))
    trial.run.side_effect = lambda *a, **kw: (
        "6:private:name" if "--rescan" in a else "active" if a[0] == "systemctl" else "30"
    )
    wired.execute(lab)
    out = capsys.readouterr().out
    assert "private" not in out and '"networks": 1' in out
    rollback.assert_called_once_with(lab)
    trial.temporary.assert_not_called()


def test_wired_guard_timer_and_identity(lab, wired):
    trial.run.side_effect = None
    trial.run.return_value = "inactive"
    with pytest.raises(RuntimeError, match="timer"):
        wired.guard(lab)
    trial.run.return_value = "active"
    lab["usb"] = "unexpected"
    with pytest.raises(RuntimeError, match="USB"):
        wired.guard(lab)


def test_wired_failed_association_restores(lab, wired, monkeypatch):
    monkeypatch.setattr(wired, "validate", Mock())
    monkeypatch.setattr(wired, "scan", Mock(return_value=[36]))
    monkeypatch.setattr(trial, "lab_helper", lambda: wired)
    monkeypatch.setattr(trial, "controlled_down", Mock())
    from uuid import uuid4

    lab.update(wired.parse(["dual", "primary", str(uuid4()), "93.184.216.34"]), management="eth0")
    trial.active.side_effect = ["old", "", "", ""]
    monkeypatch.setattr(trial, "field", lambda d, k: "30")
    monkeypatch.setattr(trial, "restore", Mock())
    monkeypatch.setattr(trial, "up", Mock(side_effect=RuntimeError("failed")))
    trial.STATE.write_text("{}")
    with pytest.raises(RuntimeError, match="failed"):
        trial.start(lab, [])
    trial.restore.assert_called_once_with(lab)
    trial.temporary.assert_called_once_with(lab, "sta", True)


@pytest.mark.parametrize("role", ["ap", "sta"])
def test_wired_transient_profile(lab, monkeypatch, role):
    db = Mock()
    db.UInt32 = db.Int64 = int
    db.Boolean = bool
    db.Dictionary.side_effect = lambda v, signature: v
    original = Mock()
    original.GetSecrets.return_value = {trial.SEC: {"psk": "test-only"}}
    lab.update(
        management="eth0",
        ap_dev="wlan2",
        sta_dev="wlan1",
        original_sta="source",
        band="a",
        channel="36",
    )
    original.GetSettings.return_value = {
        "connection": {
            "uuid": lab["original_" + role],
            "type": trial.WIFI,
            "autoconnect": role == "ap",
        },
        trial.WIFI: {
            "mode": "ap" if role == "ap" else "infrastructure",
            "bssid": b"unused",
            "band": "bg",
            "channel": 1,
            "mac-address": b"unused",
        },
        trial.SEC: {"key-mgmt": "wpa-psk"},
        "ipv4": {"method": "shared" if role == "ap" else "auto"},
    }
    monkeypatch.setattr(trial, "profile", lambda uid: original)
    monkeypatch.setattr(trial.importlib, "import_module", lambda _: db)
    trial._temporary(lab, role, True)
    data = db.Interface.return_value.AddConnectionUnsaved.call_args.args[0]
    assert data["connection"]["interface-name"] == lab[role + "_dev"]
    assert "test-only" not in str(lab)
    assert "bssid" not in data[trial.WIFI] and "mac-address" not in data[trial.WIFI]
    if role == "ap":
        assert data[trial.WIFI]["channel"] == 36
    else:
        assert "channel" not in data[trial.WIFI] and "band" not in data[trial.WIFI]
        assert data["ipv4"]["never-default"] and data["ipv4"]["ignore-auto-dns"]
    original.Update.assert_not_called()


def test_wired_restore_waits_for_readiness(lab, monkeypatch):
    lab.update(management="eth0", test_ip="93.184.216.34")
    trial.STATE.write_text("{}")
    (trial.NET / trial.STA).rename(trial.RUN / "gone")
    monkeypatch.setattr(trial, "roles", lambda n: n == 1)
    monkeypatch.setattr(trial, "up", Mock())
    monkeypatch.setattr(trial, "route", lambda ip: {"dev": "eth0"})
    states = iter(["20 (unavailable)", "30 (disconnected)", "100 (connected)"])
    monkeypatch.setattr(
        trial, "field", lambda dev, k: next(states) if k == "GENERAL.STATE" else lab["address"]
    )
    owners = {trial.AP: ""}
    trial.active.side_effect = owners.__getitem__
    trial.up.side_effect = lambda uid, dev: owners.update({dev: uid})
    trial.run.side_effect = None
    trial.run.return_value = ""
    trial.restore(lab)
    trial.up.assert_called_once_with("old", "wlan1")
    assert not trial.STATE.exists()


def test_warning_counts_exclude_sensitive_output(wired, capsys):
    import json

    wired.summarize(
        [
            "WARNING: CPU: 1 /tmp/impact-scc.private/source/phl/phl_role.c:1975",
            "WARNING: CPU: 2 /var/lib/dkms/rtl8852cu/private/phl/phl_role.c:1975",
            "private reset SuperSpeed",
            "private halrf_write_fwofld_trigger return fail",
        ]
    )
    out = capsys.readouterr().out
    assert "private" not in out
    info = json.loads(out)
    assert (
        info["trial_role_stop"]
        == info["standard_role_stop"]
        == info["superspeed_resets"]
        == info["rf_errors"]
        == 1
    )


def test_standalone_wired_recovery_copy(lab, monkeypatch):
    import runpy

    script = trial.RUN / "restore.py"
    script.write_bytes(Path(trial.__file__).read_bytes())
    assert not script.with_name("scc_lab.py").exists()
    copy = runpy.run_path(str(script))
    restore = copy["restore"]
    # Replace every external dependency before calling the snapshot.
    lab.update(management="eth0")
    (trial.NET / trial.STA).rename(trial.RUN / "gone")
    trial.STATE.write_text("{}")
    trial.active.return_value = "old"
    trial.run.side_effect = None
    trial.run.return_value = ""
    for name in ("NET", "STATE", "active", "management", "run"):
        monkeypatch.setitem(restore.__globals__, name, getattr(trial, name))
    monkeypatch.setitem(restore.__globals__, "route", lambda ip: {"dev": "eth0"})
    monkeypatch.setitem(restore.__globals__, "roles", lambda count: count == 1)
    monkeypatch.setitem(
        restore.__globals__,
        "field",
        lambda dev, key: "100" if key == "GENERAL.STATE" else lab["address"],
    )
    restore(lab)
    assert not trial.STATE.exists()


def test_ssh_fallback_rejected_before_mutation(lab, wired, monkeypatch):
    lab.update(management="eth0")
    monkeypatch.setattr(trial, "management", Mock(side_effect=RuntimeError("SSH lost")))
    with pytest.raises(RuntimeError, match="SSH lost"):
        wired.quiesce(lab)
    trial.run.assert_not_called()


def test_recovery_retains_state_on_foreign_profile(lab):
    lab.update(management="eth0")
    (trial.NET / trial.STA).rename(trial.RUN / "gone")
    trial.STATE.write_text("{}")
    trial.active.return_value = "foreign"
    with pytest.raises(RuntimeError, match="Unexpected active profile"):
        trial.restore(lab)
    assert trial.STATE.exists()
    assert not any(c.args[0] == "modprobe" or "delete" in c.args for c in trial.run.call_args_list)


@pytest.mark.parametrize("interfaces", [(), ("wlan1",), ("wlan1", "wlan2")])
def test_partial_module_recovery(lab, monkeypatch, interfaces):
    lab.update(management="eth0", ap_autoconnect="no")
    trial.STATE.write_text("{}")
    loaded = trial.RUN / "loaded"
    loaded.mkdir()
    monkeypatch.setattr(trial, "LOADED", loaded)
    for dev in (trial.AP, trial.STA):
        if dev not in interfaces:
            (trial.NET / dev).rename(trial.RUN / dev)
        else:
            (trial.NET / dev / "flags").write_text("0x0")
    baseline = False

    def run(*args, **kwargs):
        nonlocal baseline
        if args == ("modprobe", "-r", "8852cu"):
            loaded.rmdir()
        if args == ("modprobe", "8852cu"):
            for dev in interfaces:
                (trial.NET / dev).rename(trial.RUN / dev)
            (trial.RUN / trial.AP).rename(trial.NET / trial.AP)
            baseline = True
        return ""

    monkeypatch.setattr(trial, "roles", lambda n: baseline and n == 1)
    monkeypatch.setattr(trial, "controlled_down", Mock())
    monkeypatch.setattr(trial, "run", run)
    monkeypatch.setattr(trial, "route", lambda ip: {"dev": "eth0"})
    monkeypatch.setattr(
        trial, "field", lambda dev, key: "100" if key == "GENERAL.STATE" else lab["address"]
    )
    trial.active.side_effect = lambda dev: "old" if baseline else ""
    trial.restore(lab)
    trial.controlled_down.assert_called_once_with(lab, interfaces)
    assert not trial.STATE.exists()


def test_partial_module_rejects_foreign_interface(lab, monkeypatch):
    lab.update(management="eth0")
    trial.STATE.write_text("{}")
    loaded = trial.RUN / "loaded"
    loaded.mkdir()
    monkeypatch.setattr(trial, "LOADED", loaded)
    monkeypatch.setattr(trial, "roles", lambda n: False)
    (trial.NET / trial.STA).rename(trial.NET / "foreign")
    with pytest.raises(RuntimeError, match="Unexpected radio interface name"):
        trial.restore(lab)
    trial.run.assert_called_once()
    assert trial.run.call_args.args[:6] == (
        "journalctl",
        "-k",
        "-b",
        "--no-pager",
        "-o",
        "cat",
    )
    assert trial.STATE.exists()


def test_kernel_interval_sanitized(lab, wired, capsys):
    trial.run.side_effect = None
    trial.run.return_value = "reset SuperSpeed private-host private-ssid"
    with wired.kernel_stage("trial_insertion"):
        pass
    output = capsys.readouterr().out
    assert '"interval": "trial_insertion"' in output
    assert '"superspeed_resets": 1' in output
    assert "private-host" not in output
    assert "private-ssid" not in output


def test_kernel_interval_preserves_operation_failure(lab, wired, capsys):
    trial.run.side_effect = RuntimeError("private journal error")
    with pytest.raises(RuntimeError, match="operation failed"):
        with wired.kernel_stage("baseline_removal"):
            raise RuntimeError("operation failed")
    output = capsys.readouterr().out
    assert '"available": false' in output
    assert "private journal error" not in output


def test_fresh_scan_waits_for_timestamp(lab, wired, monkeypatch):
    monkeypatch.setattr(wired, "last_scan", Mock(side_effect=[10, 10, 11]))
    assert wired.fresh_scan(lab, "wlan1")
    assert wired.last_scan.call_count == 3


def test_stale_scan_never_reads_cached_rows(lab, wired, monkeypatch, capsys):
    monkeypatch.setattr(wired, "last_scan", Mock(return_value=10))
    assert wired.scan(lab, "wlan1") == []
    assert '"completed": false' in capsys.readouterr().out
    assert not any("list" in call.args for call in trial.run.call_args_list)


def test_discovery_failure_blocks_activation(lab, wired, monkeypatch):
    lab.update(stage="station", sta_dev="wlan1")
    monkeypatch.setattr(wired, "ready", Mock())
    monkeypatch.setattr(wired, "scan", Mock(return_value=[]))
    monkeypatch.setattr(wired, "activate", Mock())
    with pytest.raises(RuntimeError, match="Target network not visible"):
        wired.execute(lab)
    assert wired.scan.call_count == 3
    wired.activate.assert_not_called()


def test_activation_history_retains_failure(lab, wired, capsys):
    trial.run.side_effect = None
    trial.run.return_value = (
        "device (wlan1): state change: config -> failed (reason 'ssid-not-found', private)\n"
        "device (wlan1): state change: failed -> disconnected (reason 'none', private)\n"
        "device (wlan2): state change: config -> failed (reason 'other', private)"
    )
    wired.activation_history("wlan1", 1.0)
    output = capsys.readouterr().out
    assert '"reason": "ssid-not-found"' in output
    assert "private" not in output and "wlan2" not in output


def test_control_keeps_standard_module(lab, wired, monkeypatch):
    from uuid import uuid4

    lab.update(wired.parse(["control", "primary", str(uuid4())]), management="eth0")
    monkeypatch.setattr(trial, "lab_helper", lambda: wired)
    monkeypatch.setattr(wired, "validate", Mock())
    monkeypatch.setattr(wired, "execute", Mock())
    monkeypatch.setattr(trial, "controlled_down", Mock())
    trial.active.return_value = "old"
    trial.start(lab, [])
    wired.execute.assert_called_once_with(lab)
    trial.controlled_down.assert_called_once_with(lab, ("wlan1",))
    assert not any(c.args[0] in ("modprobe", "insmod") for c in trial.run.call_args_list)


def test_control_rejects_secondary(wired):
    from uuid import uuid4

    with pytest.raises(RuntimeError, match="primary"):
        wired.parse(["control", "secondary", str(uuid4())])


def test_control_restores_active_station(lab, monkeypatch):
    lab.update(management="eth0", stage="control")
    (trial.NET / trial.STA).rename(trial.RUN / "gone")
    trial.STATE.write_text("{}")
    monkeypatch.setattr(trial, "roles", lambda n: n == 1)
    monkeypatch.setattr(trial, "route", lambda ip: {"dev": "eth0"})
    owners = {trial.AP: lab["sta"]}
    trial.active.side_effect = owners.__getitem__
    monkeypatch.setattr(
        trial, "controlled_down", Mock(side_effect=lambda s, d: owners.update({trial.AP: ""}))
    )
    monkeypatch.setattr(trial, "up", lambda uid, dev: owners.update({dev: uid}))
    monkeypatch.setattr(
        trial,
        "field",
        lambda dev, key: (
            ("100" if owners[dev] == "old" else "30")
            if key == "GENERAL.STATE"
            else lab["address"]
        ),
    )
    trial.run.side_effect = None
    trial.run.return_value = ""
    trial.restore(lab)
    trial.controlled_down.assert_called_once_with(lab, ("wlan1",))
    assert owners[trial.AP] == "old"
    assert not trial.STATE.exists()
    assert not any(c.args[0] in ("modprobe", "insmod") for c in trial.run.call_args_list)
