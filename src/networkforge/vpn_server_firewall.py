"""! @brief Isolated nftables policy for managed UDP VPN listeners and tunnels."""

import hashlib
import json
import subprocess
from uuid import UUID

from .firewall.backend import FirewallError, run_nft
from .firewall.table import NftTable
from .vpn_server_config import VpnServerConfig
from .vpn_server_policy import ServerAccess

# These destinations require an explicit LAN decision, even with an internet uplink.
_NON_INTERNET = {
    "ip": "0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, "
    "172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/3",
    "ip6": "::/96, ::ffff:0:0/96, fc00::/7, fe80::/10, ff00::/8",
}


def render_udp_server_firewall(
    table: NftTable, server: VpnServerConfig, access: ServerAccess, *, ipv4_listener: bool = False
) -> str:
    """! @brief Render listener ingress, default-deny tunnel forwarding and scoped NAT.

    @param table Owned nftables table for the server.
    @param server Validated server configuration.
    @param access Explicit ingress and forwarding policy.
    @param ipv4_listener Whether to scope listener filtering to IPv4.
    @return nftables rules for listener and tunnel traffic.
    """
    access.validate(server)
    udp = "meta nfproto ipv4 udp" if ipv4_listener else "udp"
    tunnel = server.profile.interface
    from_peer = f'iifname "{tunnel}"'
    to_peer = f'oifname "{tunnel}"'
    established = "ct state { established, related } accept"
    lines = [
        f"table inet {table.name} {{",
        "    chain input_guard {",
        "        type filter hook input priority -15; policy accept;",
        f"        {from_peer} drop",
        f'        iifname != "{access.ingress}" {udp} dport {server.listen_port} drop',
        "    }",
        "    chain forward_guard {",
        "        type filter hook forward priority -15; policy accept;",
        f"        {from_peer} ct state invalid drop",
        f"        {to_peer} ct state invalid drop",
        f"        {from_peer} {to_peer} " + ("accept" if server.allow_peer_forwarding else "drop"),
    ]
    for network in access.lan_networks:
        family = "ip" if network.version == 4 else "ip6"
        if server.allow_lan:
            lines.extend(
                [
                    f'        {from_peer} oifname "{access.lan}" {family} daddr {network} accept',
                    f'        iifname "{access.lan}" {to_peer} {family} saddr {network} {established}',
                ]
            )
        lines.append(f"        {from_peer} {family} daddr {network} drop")
        lines.append(f"        {to_peer} {family} saddr {network} drop")
    for family, networks in _NON_INTERNET.items():
        lines.append(f"        {from_peer} {family} daddr {{ {networks} }} drop")
        lines.append(f"        {to_peer} {family} saddr {{ {networks} }} drop")
    if access.uplink is not None:
        lines.extend(
            [
                f'        {from_peer} oifname "{access.uplink}" accept',
                f'        iifname "{access.uplink}" {to_peer} {established}',
            ]
        )
    lines.extend([f"        {from_peer} drop", f"        {to_peer} drop", "    }"])
    if access.masquerade:
        lines.extend(
            ["    chain source_nat {", "        type nat hook postrouting priority srcnat;"]
        )
        for network in access.lan_networks:
            family = "ip" if network.version == 4 else "ip6"
            lines.append(f"        {from_peer} {family} daddr {network} return")
        for address in server.addresses:
            family = "ip" if address.version == 4 else "ip6"
            lines.append(
                f'        {from_peer} oifname "{access.uplink}" '
                f"{family} saddr {address.network} masquerade"
            )
        lines.append("    }")
    return "\n".join([*lines, "}", ""])


class ServerFirewall:
    """! @brief Own and identify a dedicated kernel table for one server."""

    def __init__(self, owner: UUID) -> None:
        """! @brief Derive the owned firewall table from the server identity.

        @param self Instance performing the operation.
        @param owner Identifier of the profile that owns the rules.
        """
        self.owner = owner
        self.table = NftTable(f"networkforge_server_{owner.hex}")

    def install_rules(self, rules: str) -> str:
        """! @brief Install policy exclusively and capture its kernel fingerprint.

        @param self Instance performing the operation.
        @param rules Rendered nftables ruleset.
        @return Fingerprint of the installed rules.
        """
        self.table.install(self.table.owned(rules, self.owner))
        return self.fingerprint()

    def fingerprint(self) -> str:
        """! @brief Read and fingerprint the complete installed kernel table.

        @param self Instance performing the operation.
        @return Digest of the observed firewall policy.
        """
        return hashlib.sha256(self.table.read().encode()).hexdigest()

    def remove(self) -> None:
        """! @brief Remove the dedicated table only if its ownership marker exists.

        @param self Instance performing the operation.
        """
        try:
            output = subprocess.run(
                ["nft", "--json", "list", "tables"],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            ).stdout
            entries = json.loads(output)["nftables"]
            exists = any(
                item.get("table", {}).get("name") == self.table.name
                and item["table"]["family"] == "inet"
                for item in entries
            )
            if not exists:
                return
            entries = json.loads(self.table.read())["nftables"]
            if not any(
                item.get("chain", {}).get("name") == f"owner_{self.owner.hex}" for item in entries
            ):
                raise FirewallError("Server firewall ownership cannot be verified")
        except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
            raise FirewallError("Cannot inspect server firewall ownership") from None
        run_nft(f"delete table inet {self.table.name}\n")
