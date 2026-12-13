"""Lab trial tests. Never execute target commands or access the system bus."""

import sys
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
    monkeypatch.setattr(trial.time, "sleep", lambda _: None)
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
