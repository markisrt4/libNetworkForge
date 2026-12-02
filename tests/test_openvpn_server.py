"""! @brief OpenVPN enrollment, static address authorization and profile tests."""

import stat
import tempfile
from ipaddress import ip_interface, ip_network
from pathlib import Path

import pytest

from networkforge.lifecycle_lock import LifecycleBusy
from networkforge.openvpn_learn_address import main as learn_address
from networkforge.openvpn_pki import Certificate
from networkforge.openvpn_server_admin import OpenVpnAdmin
from networkforge.openvpn_server_files import write_runtime_files
from networkforge.openvpn_server_runtime import firewall_for
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_server_config import VpnServerConfig
from networkforge.vpn_server_firewall import render_udp_server_firewall
from networkforge.vpn_server_policy import ServerAccess
from networkforge.vpn_server_store import ServerStore


@pytest.fixture
def admin(monkeypatch):
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        store = ServerStore(Path(directory) / "state")
        manager = OpenVpnAdmin(store)
        profile = VpnProfileConfig(
            "home", "tun-nf", VpnProtocol.OPENVPN, VpnRole.SERVER, store.path
        )
        config = VpnServerConfig(
            profile,
            1194,
            (ip_interface("10.79.0.1/29"), ip_interface("fd79::1/64")),
            allow_lan=True,
        )
        access = ServerAccess("wan0", lan="lan0", lan_networks=(ip_network("192.168.55.0/24"),))
        monkeypatch.setattr(
            "networkforge.openvpn_server_admin.create_authority",
            lambda _: (Certificate("ca certificate", "ca private key"), "tls key"),
        )
        monkeypatch.setattr(
            "networkforge.openvpn_server_admin.issue_certificate",
            lambda _, authority, identity, server: Certificate(
                "cert " + identity, "key " + identity
            ),
        )
        manager.install(config, access)
        yield manager


def test_enroll_export_revoke_and_reissue(admin, tmp_path):
    entry = admin.enroll("laptop")
    assert tuple(map(str, entry.peer.addresses)) == ("10.79.0.2", "fd79::2")
    output = tmp_path / "profile.ovpn"
    fresh = OpenVpnAdmin(ServerStore(admin.store.directory))
    fresh.export("laptop", "vpn.example.test", None, output)
    assert "remote vpn.example.test 1194" in output.read_text()
    assert entry.certificate.pem in output.read_text()
    assert "ca private key" not in output.read_text()
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        fresh.export("laptop", "vpn.example.test", None, output)
    fresh.change_peer("laptop", revoke=True)
    assert entry.certificate.key not in admin.store.path.read_text()
    with pytest.raises(ValueError, match="Revoked"):
        fresh.export("laptop", "vpn.example.test", None, tmp_path / "revoked")
    assert fresh.enroll("phone").peer.addresses != entry.peer.addresses
    fresh.change_peer("laptop", revoke=False)
    replacement = fresh.enroll("laptop")
    assert replacement.peer.addresses == entry.peer.addresses
    assert replacement.identity != entry.identity


def test_daemon_allowlist_credential_separation_and_anti_spoofing(admin, tmp_path, monkeypatch):
    active = admin.enroll("laptop")
    revoked = admin.enroll("phone")
    admin.change_peer("phone", revoke=True)
    with admin.store.lock():
        state = admin.load()
    write_runtime_files(tmp_path, state)
    assert list((tmp_path / "ccd").iterdir()) == [tmp_path / "ccd" / active.identity]
    client = (tmp_path / "ccd" / active.identity).read_text()
    assert "ifconfig-push 10.79.0.2 255.255.255.248" in client
    assert "ifconfig-ipv6-push fd79::2/64 fd79::1" in client
    config = (tmp_path / "server.conf").read_text()
    assert "ccd-exclusive" in config
    assert "client-to-client" not in config
    assert not (tmp_path / "ca.key").exists()
    firewall = render_udp_server_firewall(
        firewall_for(state).table, state.config, state.access, ipv4_listener=True
    )
    assert 'iifname != "wan0" meta nfproto ipv4 udp dport 1194 drop' in firewall
    assert 'iifname "tun-nf" oifname "tun-nf" drop' in firewall
    monkeypatch.chdir(tmp_path)
    assert learn_address(["add", "10.79.0.2", active.identity]) == 0
    assert learn_address(["update", "fd79:0::2/128", active.identity]) == 0
    assert learn_address(["add", "10.79.0.2", revoked.identity]) == 1
    assert learn_address(["add", "10.79.0.3", active.identity]) == 1
    assert learn_address(["add", "fd79::/64", active.identity]) == 1


def test_credential_mutation_requires_stopped_daemon(admin):
    with admin.store.lock():
        lock = admin.runtime_lock()
    with lock, pytest.raises(LifecycleBusy):
        admin.enroll("new")
    with admin.store.lock():
        assert admin.load().peers == ()


def test_renewal_changes_identity_and_preserves_peer_addresses(admin):
    entry = admin.enroll("device")
    renewed = admin.renew_peer("device")
    assert renewed.peer == entry.peer
    assert renewed.identity != entry.identity
    with admin.store.lock():
        assert admin.load().peers == (renewed,)
    admin.change_peer("device", revoke=True)
    with pytest.raises(ValueError, match="Revoked"):
        admin.renew_peer("device")
