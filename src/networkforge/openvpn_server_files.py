"""! @brief Render private OpenVPN runtime and client profiles."""

import json
import re
import shlex
import sys
from ipaddress import IPv4Interface, IPv6Interface
from pathlib import Path

from .atomic_files import write_private_no_replace
from .openvpn_server_state import SERVER_IDENTITY, OpenVpnEnrollment, OpenVpnState


def render_client(state: OpenVpnState, entry: OpenVpnEnrollment, host: str, port: int) -> str:
    """! @brief Render an inline OpenVPN profile for an authorized enrollment.

    @param state Current persistent server state.
    @param entry Peer enrollment to use for export.
    @param host Public hostname or IP address for the VPN listener.
    @param port UDP port on the public endpoint.
    @return Client profile with inline certificates and key material.
    """
    certificate = entry.certificate
    if certificate is None:
        raise ValueError("Revoked peers cannot be exported")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host) or not 1 <= port <= 65535:
        raise ValueError("Invalid IPv4 address, hostname or port")
    return (
        "client\n"
        "dev tun\n"
        "proto udp4\n"
        f"remote {host} {port}\n"
        "nobind\n"
        "remote-cert-tls server\n"
        f"verify-x509-name {SERVER_IDENTITY} name\n"
        "tls-version-min 1.2\n"
        "allow-compression no\n"
        f"<ca>\n{state.authority.pem.strip()}\n</ca>\n"
        f"<cert>\n{certificate.pem.strip()}\n</cert>\n"
        f"<key>\n{certificate.key.strip()}\n</key>\n"
        f"<tls-crypt>\n{state.tls_key.strip()}\n</tls-crypt>\n"
    )


def _render_server(state: OpenVpnState) -> str:
    config = state.config
    ipv4 = next(address for address in config.addresses if isinstance(address, IPv4Interface))
    ipv6 = next(
        (address for address in config.addresses if isinstance(address, IPv6Interface)), None
    )
    helper = shlex.join((sys.executable, "-m", "networkforge.openvpn_learn_address"))
    lines = [
        "mode server",
        "tls-server",
        "dev-type tun",
        f"dev {config.profile.interface}",
        "proto udp4",
        f"port {config.listen_port}",
        "topology subnet",
        f"ifconfig {ipv4.ip} {ipv4.network.netmask}",
        'push "topology subnet"',
        f'push "route-gateway {ipv4.ip}"',
        "ca ca.crt",
        "cert server.crt",
        "key server.key",
        "tls-crypt tls.key",
        "dh none",
        "tls-version-min 1.2",
        "verify-client-cert require",
        "remote-cert-tls client",
        "allow-compression no",
        "client-config-dir ccd",
        "ccd-exclusive",
        "script-security 2",
        f"learn-address {json.dumps(helper)}",
        "disable-dco",
        "keepalive 10 60",
        "verb 3",
    ]
    if ipv6 is not None:
        # OpenVPN needs a remote endpoint in the server directive even in subnet mode.
        remote = next(address for address in ipv6.network.hosts() if address != ipv6.ip)
        lines.append(f"ifconfig-ipv6 {ipv6} {remote}")
        if config.allow_peer_forwarding:
            lines.append(f'push "route-ipv6 {ipv6.network}"')
    if config.allow_lan:
        for network in state.access.lan_networks:
            if network.version == 4:
                lines.append(f'push "route {network.network_address} {network.netmask}"')
            elif ipv6 is not None:
                lines.append(f'push "route-ipv6 {network}"')
    if config.allow_internet:
        redirect = " ipv6" if ipv6 is not None else ""
        lines.append(f'push "redirect-gateway def1{redirect}"')
    return "\n".join(lines) + "\n"


def write_runtime_files(directory: Path, state: OpenVpnState) -> None:
    """! @brief Materialize private daemon files and a default-deny CCD allowlist.

    @param directory Directory used for private state or runtime resources.
    @param state Current persistent server state.
    """
    ccd = directory / "ccd"
    ccd.mkdir(mode=0o700)
    networks = {address.version: address for address in state.config.addresses}
    allowed: dict[str, list[str]] = {}
    for entry in state.peers:
        if entry.certificate is None:
            continue
        lines = []
        for address in entry.peer.addresses:
            gateway = networks[address.version]
            if address.version == 4:
                lines.append(f"ifconfig-push {address} {gateway.network.netmask}")
            else:
                lines.append(
                    f"ifconfig-ipv6-push {address}/{gateway.network.prefixlen} {gateway.ip}"
                )
        write_private_no_replace(ccd / entry.identity, "\n".join(lines) + "\n", prefix=".ccd-")
        allowed[entry.identity] = list(map(str, entry.peer.addresses))
    for name, content in (
        ("ca.crt", state.authority.pem),
        ("server.crt", state.server.pem),
        ("server.key", state.server.key),
        ("tls.key", state.tls_key),
        ("server.conf", _render_server(state)),
        ("peer-addresses.json", json.dumps(allowed)),
    ):
        write_private_no_replace(directory / name, content, prefix=".ovpn-")
