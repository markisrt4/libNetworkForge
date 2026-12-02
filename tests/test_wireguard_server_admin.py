"""! @brief Persistent server administration and failure ordering tests."""

import base64
import stat
import tempfile
from ipaddress import ip_interface, ip_network
from pathlib import Path

import pytest

from networkforge.keyfile_store import KeyfileStore
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_if import VpnState
from networkforge.vpn_provisioning import vpn_profile_uuid
from networkforge.vpn_server_config import VpnServerConfig
from networkforge.vpn_server_if import VpnServerStatus
from networkforge.vpn_server_policy import ServerAccess
from networkforge.vpn_server_store import ServerStore
from networkforge.wireguard_config import parse_wireguard
from networkforge.wireguard_keys import WireGuardKeyPair
from networkforge.wireguard_server_admin import WireGuardServerAdmin
from networkforge.wireguard_server_runtime import WireGuardServerRuntime


def _key(value):
    return base64.b64encode(bytes([value]) * 32).decode()


@pytest.fixture
def trusted_directory():
    # A user-selected pytest temp path can traverse shared or symlinked directories.
    with tempfile.TemporaryDirectory(prefix="networkforge-server-test-", dir="/tmp") as directory:
        yield Path(directory)


@pytest.fixture
def server(trusted_directory, monkeypatch):
    store = ServerStore(trusted_directory / "server")
    admin = WireGuardServerAdmin(store, KeyfileStore(trusted_directory))
    profile = VpnProfileConfig("home", "wg-home", VpnProtocol.WIREGUARD, VpnRole.SERVER, store.path)
    config = VpnServerConfig(
        profile, 51820, (ip_interface("10.77.0.1/29"), ip_interface("fd77::1/64"))
    )
    key_pairs = iter(WireGuardKeyPair(_key(i), _key(i + 1)) for i in range(1, 10, 2))
    monkeypatch.setattr(
        "networkforge.wireguard_server_admin.generate_key_pair", lambda: next(key_pairs)
    )
    monkeypatch.setattr(
        "networkforge.wireguard_server_admin.generate_preshared_key", lambda: _key(31)
    )
    actions = []
    monkeypatch.setattr(WireGuardServerRuntime, "install", lambda self: actions.append("install"))
    monkeypatch.setattr(WireGuardServerRuntime, "stop", lambda self: actions.append("stop"))
    monkeypatch.setattr(
        WireGuardServerRuntime, "get_status", lambda self: VpnServerStatus(VpnState.ACTIVE, True)
    )
    monkeypatch.setattr(
        WireGuardServerRuntime,
        "start",
        lambda self: actions.append(
            tuple(peer.public_key for peer in parse_wireguard(self.state.source()).peers)
        ),
    )
    admin.install(config, ServerAccess("eth0"))
    return admin, actions


def test_enrollment_survives_restart_and_revocation_reserves_addresses(server, tmp_path):
    admin, actions = server
    peer = admin.enroll("laptop")
    assert tuple(map(str, peer.peer.addresses)) == ("10.77.0.2", "fd77::2")
    assert actions == ["install", "stop", (peer.keys.public_key,)]
    assert stat.S_IMODE(admin.store.path.stat().st_mode) == 0o600

    restored = WireGuardServerAdmin(ServerStore(admin.store.directory), admin.profiles)
    config = tmp_path / "client.conf"
    restored.export(
        "laptop", "vpn.example.test:51820", (ip_network("10.77.0.0/29"),), config, qr=False
    )
    assert parse_wireguard(config.read_text()).private_key == peer.keys.private_key
    assert stat.S_IMODE(config.stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        restored.export(
            "laptop", "vpn.example.test:51820", (ip_network("10.77.0.0/29"),), config, qr=False
        )

    restored.change_peer("laptop", revoke=True)
    assert actions[-2:] == ["stop", ()]
    assert peer.keys.private_key not in admin.store.path.read_text()
    with pytest.raises(ValueError, match="Revoked"):
        restored.export(
            "laptop", "vpn.example.test:51820", (ip_network("10.77.0.0/29"),), config, qr=False
        )
    other = restored.enroll("phone")
    assert other.peer.addresses != peer.peer.addresses
    restored.change_peer("laptop", revoke=False)
    new = restored.enroll("laptop")
    assert new.peer.addresses == peer.peer.addresses
    assert new.keys.public_key != peer.keys.public_key


def test_failed_deactivation_preserves_previous_snapshot(server, monkeypatch):
    admin, _ = server

    def fail(self):
        raise RuntimeError("simulated active interface")

    monkeypatch.setattr(WireGuardServerRuntime, "stop", fail)
    with pytest.raises(RuntimeError):
        admin.enroll("laptop")
    with admin.store.lock():
        assert admin.load().peers == ()


def test_server_uuid_is_distinct_from_client(server):
    admin, _ = server
    with admin.store.lock():
        profile = admin.load().config.profile
    client = VpnProfileConfig(
        profile.name, "wg-client", profile.protocol, VpnRole.CLIENT, profile.config_file
    )
    assert vpn_profile_uuid(client) != vpn_profile_uuid(profile)


def test_qr_uses_stdin_and_private_publication(server, monkeypatch, tmp_path):
    admin, _ = server
    peer = admin.enroll("phone")
    invoked = []

    def qr(arguments, *, input, **options):
        assert peer.keys.private_key in input
        assert all(peer.keys.private_key not in arg for arg in arguments)
        invoked.append(arguments)
        return type("Result", (), {"stdout": "<svg/>"})()

    monkeypatch.setattr("networkforge.wireguard_server_admin.subprocess.run", qr)
    output = tmp_path / "profile.svg"
    admin.export("phone", "vpn.example.test:51820", (ip_network("10.77.0.0/29"),), output, qr=True)
    assert len(invoked) == 1
    assert output.read_text() == "<svg/>"
    assert stat.S_IMODE(output.stat().st_mode) == 0o600


def test_state_directory_rejects_symlink(server, trusted_directory):
    admin, _ = server
    alias = trusted_directory / "alias"
    alias.symlink_to(admin.store.directory, target_is_directory=True)
    with pytest.raises(ValueError, match="privately owned"), ServerStore(alias).lock():
        pytest.fail("A symlink must never be locked")


def test_state_directory_rejects_writable_parent(trusted_directory):
    parent = trusted_directory / "shared"
    parent.mkdir()
    parent.chmod(0o770)
    with (
        pytest.raises(ValueError, match="Untrusted VPN server state parent directory"),
        ServerStore(parent / "server").lock(),
    ):
        pytest.fail("A writable ancestor must be rejected")
