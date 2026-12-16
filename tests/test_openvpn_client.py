"""! @brief Managed client profile and server-export interoperability coverage."""

from ipaddress import ip_address, ip_interface, ip_network
from pathlib import Path

import pytest

from networkforge.openvpn_client_config import parse_openvpn_client
from networkforge.openvpn_pki import Certificate
from networkforge.openvpn_server_files import render_client
from networkforge.openvpn_server_state import OpenVpnEnrollment, OpenVpnState
from networkforge.vpn_client_plan import plan_protected_client, plan_protected_openvpn
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_provisioning import VpnProvisioningError, vpn_profile_uuid
from networkforge.vpn_server_config import VpnServerConfig
from networkforge.vpn_server_peer import VpnServerPeer
from networkforge.vpn_server_policy import ServerAccess
from networkforge.wireguard_config import parse_wireguard
from networkforge.wireguard_keys import WireGuardKeyPair
from networkforge.wireguard_peer_export import render_client_profile


def _certificate() -> Certificate:
    return Certificate(
        "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----",
        "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----",
    )


@pytest.fixture
def exported_openvpn():
    profile = VpnProfileConfig(
        "home", "tun-home", VpnProtocol.OPENVPN, VpnRole.SERVER, Path("/vpn")
    )
    config = VpnServerConfig(profile, 1194, (ip_interface("10.79.0.1/24"),))
    cert = _certificate()
    state = OpenVpnState(
        config,
        ServerAccess("wan0"),
        cert,
        cert,
        "# OpenVPN key\n-----BEGIN OpenVPN Static key V1-----\naabbcc\n"
        "-----END OpenVPN Static key V1-----",
    )
    entry = OpenVpnEnrollment(
        VpnServerPeer("device", (ip_address("10.79.0.2"),)), "nf-" + "1" * 32, cert
    )
    return render_client(state, entry, "198.51.100.2", 1194)


def test_import_export_roundtrip_enforces_local_routing(exported_openvpn):
    profile = parse_openvpn_client(exported_openvpn)
    rendered = profile.render("tun-safe", ipv6=True)
    assert "dev tun-safe" in rendered
    assert "ifconfig-noexec" in rendered
    assert "route-nopull" in rendered and "route-noexec" in rendered
    assert 'pull-filter ignore ""' in rendered
    assert 'pull-filter accept "ifconfig-ipv6 "' in rendered
    assert 'pull-filter accept "ifconfig-ipv6 "' not in profile.render("tun-safe", ipv6=False)
    assert "PRIVATE KEY" not in repr(profile)
    assert profile.endpoint == ip_address("198.51.100.2")


@pytest.mark.parametrize(
    "directive",
    [
        "up /tmp/hook",
        "route-up /tmp/hook",
        "plugin bad.so",
        "config extra.ovpn",
        "ca /etc/ca.pem",
        "remote 198.51.100.5 1194",
        "pull-filter accept route",
    ],
)
def test_rejects_untrusted_profile_directives(exported_openvpn, directive):
    with pytest.raises(VpnProvisioningError):
        parse_openvpn_client(exported_openvpn + directive + "\n")


def test_rejects_hostname_and_unpinned_server(exported_openvpn):
    with pytest.raises(VpnProvisioningError, match="numeric"):
        parse_openvpn_client(exported_openvpn.replace("198.51.100.2", "vpn.example"))
    with pytest.raises(VpnProvisioningError, match="pinned"):
        parse_openvpn_client(exported_openvpn.replace(" name\n", " name-prefix\n"))


def test_plans_dual_stack_openvpn_and_wireguard_export():
    dns = (ip_address("10.77.0.1"),)
    wg_config = VpnProfileConfig(
        "travel",
        "wg-client",
        VpnProtocol.WIREGUARD,
        VpnRole.CLIENT,
        Path("/vpn"),
        dns_servers=dns,
    )
    ovpn_config = VpnProfileConfig(
        "travel",
        "tun-client",
        VpnProtocol.OPENVPN,
        VpnRole.CLIENT,
        Path("/vpn"),
        dns_servers=dns,
    )
    assert vpn_profile_uuid(wg_config) != vpn_profile_uuid(ovpn_config)
    wireguard = VpnServerConfig(
        VpnProfileConfig("home", "wg-home", VpnProtocol.WIREGUARD, VpnRole.SERVER, Path("/server")),
        51820,
        (ip_interface("10.77.0.1/24"), ip_interface("fd77::1/64")),
    )
    defaults = (ip_network("0.0.0.0/0"), ip_network("::/0"))
    key = "AQIDBAUGBwgJCgsMDQ4PEBESExQVFhcYGRobHB0eHyA="
    source = render_client_profile(
        wireguard,
        VpnServerPeer("client", (ip_address("10.77.0.2"), ip_address("fd77::2"))),
        WireGuardKeyPair(key, key),
        key,
        "198.51.100.2:51820",
        defaults,
    )
    wg = plan_protected_client(wg_config, parse_wireguard(source), "lan0", 1000, 2000)
    ovpn = plan_protected_openvpn(ovpn_config, "lan0", 1000, 2000, ipv6=True)
    assert wg.routes.destinations == ovpn.routes.destinations == defaults
    assert wg.firewall.protect_dns and ovpn.firewall.protect_dns


def test_management_readiness_requires_connected_success(monkeypatch, tmp_path):
    from io import BytesIO
    from unittest.mock import MagicMock

    from networkforge.openvpn_client_runtime import OpenVpnTunnel

    process = MagicMock()
    process.poll.return_value = None
    channel = MagicMock()
    channel.__enter__.return_value = channel
    channel.makefile.return_value = BytesIO(
        b">INFO:Management ready\n"
        b"12,GET_CONFIG,Initialization Sequence Completed\n"
        b"13,CONNECTED,SUCCESS,10.79.0.2\nEND\n"
    )
    monkeypatch.setattr("networkforge.openvpn_client_runtime.socket.socket", lambda *_: channel)
    OpenVpnTunnel._wait_for_tls(process, tmp_path / "state.sock")
    channel.sendall.assert_called_once_with(b"state\n")


def test_management_readiness_rejects_an_exited_daemon(tmp_path):
    from unittest.mock import MagicMock

    from networkforge.openvpn_client_runtime import OpenVpnTunnel
    from networkforge.profile_lifecycle import LifecycleError

    process = MagicMock()
    process.poll.return_value = 1
    with pytest.raises(LifecycleError, match="authenticated"):
        OpenVpnTunnel._wait_for_tls(process, tmp_path / "state.sock")
