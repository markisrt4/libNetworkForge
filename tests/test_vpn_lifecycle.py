"""Tests for managed VPN storage and routing intent."""

import base64
import stat
from dataclasses import replace
from pathlib import Path

import pytest

from networkforge.profile_lifecycle import LifecycleError, ProfileLifecycle
from networkforge.profile_store import MARKER, ProfileStore
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_provisioning import VpnProvisioningError, vpn_profile_uuid
from networkforge.vpn_routes import plan_client_routes
from networkforge.wireguard_config import parse_wireguard

KEY = base64.b64encode(bytes(range(32))).decode()
PEER = base64.b64encode(bytes(range(1, 33))).decode()
CONFIG = (
    f"[Interface]\nPrivateKey={KEY}\nAddress=10.0.0.2/24\n"
    f"[Peer]\nPublicKey={PEER}\nAllowedIPs=0.0.0.0/0\nEndpoint=vpn.example.org:51820\n"
)


@pytest.fixture
def profile(tmp_path: Path) -> VpnProfileConfig:
    source = tmp_path / "wg.conf"
    source.write_text(CONFIG, encoding="utf-8")
    source.chmod(0o600)
    return VpnProfileConfig("travel", "wg0", VpnProtocol.WIREGUARD, VpnRole.CLIENT, source)


def test_store_round_trip(tmp_path: Path, profile: VpnProfileConfig) -> None:
    store = ProfileStore(tmp_path)
    path = store.install(profile)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_text().startswith(MARKER)
    assert store.install(profile) == path
    assert store.remove(profile)
    assert not store.remove(profile)


def test_activation_blocked(tmp_path: Path, profile: VpnProfileConfig) -> None:
    store = ProfileStore(tmp_path)
    path = store.install(profile)
    calls: list[list[str]] = []

    def run(arguments: list[str]) -> str:
        calls.append(arguments)
        if "UUID,FILENAME" in arguments:
            return f"{vpn_profile_uuid(profile)}:{path}"
        return ""

    with pytest.raises(LifecycleError, match="verified routing"):
        ProfileLifecycle(store, run).start(profile)
    assert not any("up" in call for call in calls)


def test_active_removal_rejected(tmp_path: Path, profile: VpnProfileConfig) -> None:
    store = ProfileStore(tmp_path)
    path = store.install(profile)

    def run(arguments: list[str]) -> str:
        return vpn_profile_uuid(profile) if "--active" in arguments else ""

    with pytest.raises(LifecycleError, match="before removal"):
        ProfileLifecycle(store, run).remove(profile)
    assert path.exists()


def test_full_tunnel_plan(profile: VpnProfileConfig) -> None:
    plan = plan_client_routes(profile, parse_wireguard(CONFIG))
    assert plan.interface == "wg0"
    assert tuple(map(str, plan.destinations)) == ("0.0.0.0/0",)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("0.0.0.0/0", "10.0.0.0/24"),
        ("Endpoint=vpn.example.org:51820", ""),
        ("0.0.0.0/0", "0.0.0.0/0, ::/0"),
    ],
)
def test_invalid_route_plan(profile: VpnProfileConfig, old: str, new: str) -> None:
    with pytest.raises(VpnProvisioningError):
        plan_client_routes(profile, parse_wireguard(CONFIG.replace(old, new)))


def test_server_not_client(profile: VpnProfileConfig) -> None:
    with pytest.raises(VpnProvisioningError):
        plan_client_routes(replace(profile, role=VpnRole.SERVER), parse_wireguard(CONFIG))
