"""! @brief Strict import of inline certificate OpenVPN client profiles."""

import re
from dataclasses import dataclass, field
from ipaddress import IPv4Address

from .firewall_rules import validate_interface
from .vpn_provisioning import VpnProvisioningError

_REQUIRED = {
    ("client",),
    ("dev", "tun"),
    ("proto", "udp4"),
    ("nobind",),
    ("remote-cert-tls", "server"),
    ("tls-version-min", "1.2"),
    ("allow-compression", "no"),
}
_LABELS = {
    "ca": ("CERTIFICATE",),
    "cert": ("CERTIFICATE",),
    "key": ("PRIVATE KEY", "EC PRIVATE KEY", "RSA PRIVATE KEY"),
    "tls-crypt": ("OpenVPN Static key V1",),
}


@dataclass(frozen=True, slots=True)
class OpenVpnClientConfig:
    """! @brief Numeric remote and validated inline credentials."""

    endpoint: IPv4Address
    port: int
    identity: str
    credentials: tuple[tuple[str, str], ...] = field(repr=False)

    def render(self, interface: str, *, ipv6: bool) -> str:
        """! @brief Render trusted options without applying server-pushed routes or DNS.

        @param self Instance performing the operation.
        @param interface Linux network interface name.
        @param ipv6 Whether to configure IPv6 tunnel support.
        @return Sanitized OpenVPN client configuration.
        """
        validate_interface(interface)
        lines = [
            "client",
            "dev-type tun",
            f"dev {interface}",
            "proto udp4",
            f"remote {self.endpoint} {self.port}",
            "nobind",
            "remote-cert-tls server",
            f"verify-x509-name {self.identity} name",
            "tls-version-min 1.2",
            "allow-compression no",
            "disable-dco",
            "route-nopull",
            "route-noexec",
            "ifconfig-noexec",
            "script-security 1",
            "remap-usr1 SIGTERM",
            "ping 10",
            "ping-exit 60",
            "connect-retry-max 1",
            "verb 3",
        ]
        options = ["ifconfig ", "topology subnet", "peer-id ", "cipher "]
        if ipv6:
            options.append("ifconfig-ipv6 ")
        for option in options:
            lines.append(f'pull-filter accept "{option}"')
        lines.append('pull-filter ignore ""')
        for name, content in self.credentials:
            lines.extend((f"<{name}>", content, f"</{name}>"))
        return "\n".join(lines) + "\n"


def _inline(name: str, rows: list[str], index: int) -> tuple[str, int]:
    payload: list[str] = []
    while index < len(rows) and rows[index] != f"</{name}>":
        line = rows[index]
        if line and not (name == "tls-crypt" and line.startswith("#")):
            payload.append(line)
        index += 1
    if index == len(rows) or len(payload) < 3:
        raise VpnProvisioningError("Invalid OpenVPN inline credential")
    for label in _LABELS[name]:
        if payload[0] == f"-----BEGIN {label}-----" and payload[-1] == f"-----END {label}-----":
            pattern = r"[0-9a-fA-F]+" if name == "tls-crypt" else r"[A-Za-z0-9+/]+={0,2}"
            if all(re.fullmatch(pattern, line) for line in payload[1:-1]):
                return "\n".join(payload), index + 1
    raise VpnProvisioningError("Invalid OpenVPN inline credential")


def parse_openvpn_client(content: str) -> OpenVpnClientConfig:
    """! @brief Import only the authenticated, self-contained profile format we export.

    @param content Configuration text, which may contain private credentials.
    @return Validated endpoint, server name and inline credentials.
    """
    rows = [line.strip() for line in content.splitlines()]
    directives: dict[str, tuple[str, ...]] = {}
    credentials: dict[str, str] = {}
    index = 0
    while index < len(rows):
        line = rows[index]
        index += 1
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("<") and line.endswith(">"):
            name = line[1:-1]
            if name not in _LABELS or name in credentials:
                raise VpnProvisioningError("Unknown or duplicate OpenVPN inline credential")
            credentials[name], index = _inline(name, rows, index)
            continue
        fields = tuple(line.split())
        name = fields[0]
        if name in directives or (
            fields not in _REQUIRED and name not in {"remote", "verify-x509-name"}
        ):
            raise VpnProvisioningError("Unsupported or duplicate OpenVPN directive")
        directives[name] = fields

    if not _REQUIRED.issubset(directives.values()) or credentials.keys() != _LABELS.keys():
        raise VpnProvisioningError("Incomplete OpenVPN client profile")
    try:
        _, host, port_text = directives["remote"]
        _, identity, match_type = directives["verify-x509-name"]
        endpoint = IPv4Address(host)
        if not re.fullmatch(r"[0-9]{1,5}", port_text):
            raise ValueError
        port = int(port_text)
        if (
            not 1 <= port <= 65535
            or endpoint.is_unspecified
            or endpoint.is_multicast
            or endpoint.is_loopback
            or match_type != "name"
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", identity)
        ):
            raise ValueError
    except (KeyError, ValueError):
        raise VpnProvisioningError(
            "OpenVPN requires a numeric IPv4 remote and pinned server name"
        ) from None
    return OpenVpnClientConfig(endpoint, port, identity, tuple(credentials.items()))
