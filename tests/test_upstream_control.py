"""Isolated upstream activation, credential, HTTP and policy tests."""

import io
import json
import sys
import time
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest

from networkforge.nm_backend import LifecycleError
from networkforge.upstream_control import MODES, SEC, WIFI, Join, Wireless, associate
from networkforge.upstream_status import Preference, observe
from networkforge.upstream_wifi import NearbyNetwork, UpstreamAdapter, parse_scan

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "products" / "impact-vpn"))
from backend.broker import Controller
from backend.internet import Internet

ADAPTER = UpstreamAdapter("radio0", "02:00:00:00:00:01", "local0", "02:00:00:00:00:02")


@pytest.mark.parametrize(
    "state,reason,error",
    [
        (120, 7, "credentials_needed"),
        (30, 5, "address_failed"),
        (120, 53, "not_found"),
        (120, 8, "unable_to_connect"),
    ],
)
def test_compensate(state, reason, error):
    radio = Mock()
    radio.state.return_value = state, reason
    with pytest.raises(LifecycleError, match=error):
        associate(radio, "trial", "old", Event())
    radio.rollback.assert_called_once_with("trial", "old")
    radio.finish.assert_not_called()


@pytest.mark.parametrize("cancelled", [True, False])
def test_interrupt(cancelled):
    radio = Mock()
    flag = Event()
    if cancelled:
        flag.set()
    with pytest.raises(LifecycleError, match="cancelled" if cancelled else "timeout"):
        associate(radio, "trial", None, flag, 0)
    radio.rollback.assert_called_once_with("trial", None)


def fake(tmp_path):
    with patch("networkforge.upstream_control.importlib.import_module") as load:
        radio = Wireless(ADAPTER, tmp_path, str(uuid4()))
        db = load.return_value
        db.ByteArray.side_effect = bytes
        db.Dictionary.side_effect = lambda value, signature: value
        db.Array.side_effect = lambda value, signature: value
        db.Int32.side_effect = int
        db.Int64.side_effect = int
        db.Boolean.side_effect = bool
        db.ObjectPath.side_effect = str
    return radio


@pytest.mark.parametrize("mode", ["open", "wpa-psk", "sae"])
def test_trial_commit_and_forget(tmp_path, mode):
    radio = fake(tmp_path)
    secret = "" if mode == "open" else "synthetic-secret"
    join = Join("Guest: café", mode, secret, True)
    with patch.object(radio, "_device", return_value="/device"):
        uid = radio.stage(join)
        config = radio.settings.AddConnectionUnsaved.call_args.args[0]
        assert not config["connection"]["autoconnect"]
        assert config[WIFI]["hidden"] and config[WIFI]["mode"] == "infrastructure"
        assert (tmp_path / uid).stat().st_mode & 0o077 == 0
        profile = Mock()
        profile.GetSettings.return_value = config
        if secret:
            assert secret not in repr(join) and secret not in (tmp_path / uid).read_text()
            assert config[SEC]["psk"] == secret and config[SEC]["proto"] == ["rsn"]
            profile.GetSecrets.return_value = {SEC: {"psk": secret}}
        else:
            assert SEC not in config
        with (
            patch.object(radio, "_profile", return_value=profile),
            patch.object(radio, "current", return_value=uid),
            patch.object(radio, "state", return_value=(100, 0)),
            patch.object(radio, "_uuids", return_value=set()),
            patch.object(radio, "deactivate"),
        ):
            associate(radio, uid, None, Event())
            assert profile.Update.call_args.args[0]["connection"]["autoconnect"]
            assert "interface-name" not in config["connection"]
            radio.adapter = UpstreamAdapter(
                "renamed", ADAPTER.mac, ADAPTER.lan_interface, ADAPTER.lan_mac
            )
            assert radio._owned(uid)[1] == join.name
            config["connection"]["interface-name"] = "foreign"
            with pytest.raises(LifecycleError):
                radio._owned(uid)
            del config["connection"]["interface-name"]
            config[WIFI]["mode"] = "ap"
            with pytest.raises(LifecycleError):
                radio.remove(uid, True)
            profile.Delete.assert_not_called()
            config[WIFI]["mode"] = "infrastructure"
            radio.remove(uid, True)
            profile.Delete.assert_called_once()
            assert not (tmp_path / uid).exists()


def test_reject_foreign(tmp_path):
    radio = fake(tmp_path)
    for uid in (radio.lan, str(uuid4())):
        with pytest.raises(LifecycleError):
            radio.remove(uid, True)
    radio.settings.GetConnectionByUuid.assert_not_called()


def test_identity_and_hotplug(tmp_path):
    for name, mac in (("radio0", ADAPTER.mac), ("local0", ADAPTER.lan_mac)):
        path = tmp_path / name
        path.mkdir()
        (path / "address").write_text(mac)
        (path / "phy80211").symlink_to(tmp_path)
    with pytest.raises(LifecycleError, match="radios"):
        ADAPTER.verify(tmp_path)
    (tmp_path / "radio0" / "address").unlink()
    with pytest.raises(LifecycleError, match="unavailable"):
        ADAPTER.verify(tmp_path)


def test_safety_and_scan():
    assert parse_scan(r"a\\b:22:WEP")[0].name == "a\\b"
    assert MODES["WPA2 WPA3"] == "sae"
    assert "WPA2 802.1X" not in MODES
    for name, mode, password in (
        ("a", "open", "unsafe"),
        ("a", "wep", ""),
        ("a", "wpa-psk", "short"),
        ("é" * 17, "open", ""),
        ("a\nb", "open", ""),
    ):
        with pytest.raises(ValueError):
            Join(name, mode, password)


def test_concurrent_and_unsupported():
    control = Controller(ADAPTER, "protected", "wire", "")
    control.networks = {"n": NearbyNetwork("<script>", 90, "WEP")}
    control.expires = time.monotonic() + 20
    assert control.request("status", {})["networks"][0]["security"] == "unsupported"
    for action, args in (
        ("connect", {"id": "n", "password": ""}),
        ("disconnect", {"interface": "local0"}),
        ("forget", {"saved": "other"}),
    ):
        with pytest.raises(ValueError):
            control.request(action, args)
    control.phase = "connect"
    assert control.request("scan", {}) == {"error": "busy"}
    control.request("cancel", {})
    assert control.cancel.is_set()


def test_hysteresis():
    policy = Preference()
    assert policy.desired(3, 4, 100) == 600
    assert policy.desired(3, 4, 114) == 600
    policy.metric = policy.desired(3, 4, 116)
    assert policy.metric == 50
    assert policy.desired(4, 4, 120) == 50
    assert policy.desired(4, 4, 136) == 600


@pytest.mark.parametrize(
    "code,response,online", [(0, b"204", True), (0, b"200", None), (6, b"", None), (28, b"", None)]
)
def test_no_bypass(code, response, online):
    with (
        patch("networkforge.upstream_status.run_nmcli", return_value="radio0:connected"),
        patch("subprocess.check_output", return_value=b"[]"),
        patch("subprocess.run") as run,
    ):
        run.return_value.returncode = code
        run.return_value.stdout = response
        result = observe("wire", "radio0", "local0", "https://example.org/check")
        assert not result["route"] and result.get("internet") == online
        if code == 6:
            assert result["dns"] is False
        assert not {"--interface", "-k", "-L", "--resolve"} & set(run.call_args.args[0])


def test_bridge():
    origin = "https://device.example"
    env = {
        "PATH_INFO": "/api/v1/internet/scan",
        "REQUEST_METHOD": "POST",
        "CONTENT_LENGTH": "2",
        "CONTENT_TYPE": "application/json",
        "HTTP_ORIGIN": origin,
        "HTTP_X_IMPACT_REQUEST": "1",
    }
    api = Internet()
    with patch("backend.internet.exchange", return_value={"phase": "scan"}) as exchange:
        for field, value, status in (
            ("HTTP_ORIGIN", "https://other.example", 403),
            ("HTTP_X_IMPACT_REQUEST", "", 403),
            ("CONTENT_LENGTH", "9000", 413),
            ("CONTENT_TYPE", "text/plain", 400),
            ("REQUEST_METHOD", "GET", 405),
        ):
            assert api.dispatch({**env, field: value}, origin)[0] == status
        exchange.assert_not_called()
        for body in (b"{", b"[]", json.dumps({"action": "forget"}).encode()):
            assert (
                api.dispatch(
                    {**env, "wsgi.input": io.BytesIO(body), "CONTENT_LENGTH": str(len(body))},
                    origin,
                )[0]
                == 400
            )
        assert api.dispatch({**env, "wsgi.input": io.BytesIO(b"{}")}, origin)[0] == 202
        exchange.assert_called_once_with({"action": "scan"})


def test_reconcile_interrupted_trial(tmp_path):
    radio = fake(tmp_path)
    trial, saved, other = (str(uuid4()) for _ in range(3))
    for uid in (trial, saved):
        (tmp_path / uid).write_text("{}")
    with (
        patch.object(radio, "current", return_value=saved),
        patch.object(radio, "_uuids", return_value={trial, saved, other, radio.lan}),
        patch.object(radio, "_persisted", side_effect=lambda uid: uid == saved),
        patch.object(radio, "_owned") as owned,
        patch.object(radio, "remove") as remove,
    ):
        profile = Mock()
        profile.GetSettings.return_value = {"connection": {"autoconnect": False}}
        owned.return_value = profile, "synthetic"
        radio.db.Interface.return_value.Get.return_value = ""
        assert radio.reconcile()
        owned.assert_called_once_with(trial)
        remove.assert_called_once_with(trial, True)
        radio.db.Interface.return_value.Get.return_value = "/existing"
        with pytest.raises(LifecycleError):
            radio.reconcile()
        remove.assert_called_once()
        radio.pending = trial
        assert not radio.released()
