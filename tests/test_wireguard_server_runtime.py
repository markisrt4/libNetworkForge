"""! @brief Integration of owned keyfile provisioning and firewall activation ordering."""

import base64
from ipaddress import ip_interface

import pytest

from networkforge.keyfile_store import KeyfileStore
from networkforge.nm_backend import LifecycleError
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_server_config import VpnServerConfig
from networkforge.vpn_server_policy import ServerAccess
from networkforge.wireguard_keys import WireGuardKeyPair
from networkforge.wireguard_server_runtime import WireGuardServerRuntime
from networkforge.wireguard_server_state import WireGuardServerState


@pytest.mark.parametrize("failure", [False, True])
def test_policy_precedes_activation_and_failed_verification_rolls_back(
    tmp_path, monkeypatch, failure
):
    profile = VpnProfileConfig(
        "test", "nf-test", VpnProtocol.WIREGUARD, VpnRole.SERVER, tmp_path / "state"
    )
    config = VpnServerConfig(profile, 51820, (ip_interface("10.77.0.1/24"),))
    state = WireGuardServerState(
        config,
        ServerAccess("eth0"),
        WireGuardKeyPair(base64.b64encode(bytes(32)).decode(), "server"),
    )
    runtime = WireGuardServerRuntime(state, tmp_path, KeyfileStore(tmp_path))
    events = []
    loaded = False
    running = False

    def run(arguments):
        nonlocal loaded, running
        match arguments[:2]:
            case ["connection", "load"]:
                assert runtime.path.read_text().startswith("# Managed by libNetworkForge")
                loaded = True
            case ["connection", "up"]:
                events.append("up")
                running = True
            case ["connection", "down"]:
                events.append("down")
                running = False
            case _:
                raise AssertionError(arguments)
        return ""

    def verify():
        events.append("verify")
        assert running
        if failure:
            raise LifecycleError("simulated verification failure")

    monkeypatch.setattr(runtime, "_run", run)
    monkeypatch.setattr(runtime, "_filenames", lambda _: [str(runtime.path)] if loaded else [])
    monkeypatch.setattr(runtime, "_active_devices", dict)
    monkeypatch.setattr(
        runtime,
        "_uuids",
        lambda *, active=True: {runtime.identifier} if active and running else set(),
    )
    monkeypatch.setattr(runtime, "_verify_network_is_free", lambda: None)
    monkeypatch.setattr(
        "networkforge.wireguard_server_runtime.verify_loaded_settings", lambda *_: None
    )
    monkeypatch.setattr(runtime.firewall, "remove", lambda: events.append("unfilter"))
    monkeypatch.setattr(
        runtime.firewall, "install", lambda _: events.append("filter") or "fingerprint"
    )
    monkeypatch.setattr(runtime, "_verify", verify)

    if failure:
        with pytest.raises(LifecycleError):
            runtime.start()
        assert events == ["unfilter", "filter", "up", "verify", "down", "unfilter"]
        assert not runtime.fingerprint_path.exists()
    else:
        runtime.start()
        runtime.stop()
        assert events == ["unfilter", "filter", "up", "verify", "down", "unfilter"]
