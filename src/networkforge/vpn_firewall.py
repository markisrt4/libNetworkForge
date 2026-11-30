"""! @brief Render an isolated nftables forwarding guard for a VPN router."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class VpnForwardPolicy:
    """! @brief Dedicated LAN and tunnel interfaces for protected forwarding."""

    lan_interface: str
    tunnel_interface: str
    protect_dns: bool = False
    masquerade_ipv4: bool = False

    def __post_init__(self) -> None:
        """! @brief Reject unsafe or overlapping interface identifiers."""
        for interface in (self.lan_interface, self.tunnel_interface):
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}", interface):
                raise ValueError("Invalid firewall interface")
        if self.lan_interface == self.tunnel_interface:
            raise ValueError("LAN and tunnel interfaces must differ")


def render_forward_guard(policy: VpnForwardPolicy) -> str:
    """! @brief Render a dual-stack forwarding guard with optional DNS isolation.
    @param policy Protected LAN and tunnel interface configuration.
    @return nftables ruleset for a dedicated table.
    """
    lan = policy.lan_interface
    tunnel = policy.tunnel_interface
    dns = ""
    if policy.protect_dns:
        dns = (
            "    chain dns_input {\n"
            "        type filter hook input priority -10; policy accept;\n"
            f'        iifname "{lan}" udp dport 53 drop\n'
            f'        iifname "{lan}" tcp dport 53 drop\n'
            "    }\n"
            "    chain dns_output {\n"
            "        type filter hook output priority -10; policy accept;\n"
            f'        oifname != "{tunnel}" udp dport 53 drop\n'
            f'        oifname != "{tunnel}" tcp dport 53 drop\n'
            "    }\n"
        )
    nat = ""
    if policy.masquerade_ipv4:
        nat = (
            "    chain vpn_nat {\n"
            "        type nat hook postrouting priority 90; policy accept;\n"
            f'        iifname "{lan}" oifname "{tunnel}" meta nfproto ipv4 masquerade\n'
            "    }\n"
        )
    return (
        "table inet networkforge_vpn {\n"
        "    chain forward_guard {\n"
        "        type filter hook forward priority -10; policy accept;\n"
        f'        iifname "{lan}" oifname != "{tunnel}" drop\n'
        f'        oifname "{lan}" iifname != "{tunnel}" drop\n'
        f'        oifname "{lan}" ct state != {{ established, related }} drop\n'
        "    }\n"
        f"{dns}{nat}}}\n"
    )
