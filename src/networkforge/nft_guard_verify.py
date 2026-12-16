"""! @brief Structural verification of the dedicated VPN firewall table."""

from typing import Any
from uuid import UUID

from .dns_firewall import dns_guard_inventory
from .nft_inventory import matches_inventory
from .vpn_firewall import VpnForwardPolicy


def matches_guard(raw: str, policy: VpnForwardPolicy, owner: UUID) -> bool:
    """! @brief Check the complete managed table against expected JSON semantics.

    @param raw Observed nftables inventory in JSON format.
    @param policy Forwarding policy for the protected interfaces.
    @param owner Identifier of the profile that owns the rules.
    @return Whether the observed inventory matches the expected guard.
    """
    common = {"family": "inet", "table": "networkforge_vpn"}
    lan = policy.lan_interface
    tunnel = policy.tunnel_interface

    def match(key: str, op: str, right: object) -> dict[str, object]:
        return {"match": {"left": {"meta": {"key": key}}, "op": op, "right": right}}

    state = {
        "match": {
            "left": {"ct": {"key": "state"}},
            "op": "!=",
            "right": {"set": ["established", "related"]},
        }
    }
    expected: list[tuple[str, dict[str, Any]]] = [
        (
            "table",
            {"family": "inet", "name": "networkforge_vpn"},
        ),
        (
            "chain",
            {**common, "name": f"owner_{owner.hex}"},
        ),
        (
            "chain",
            {
                **common,
                "name": "forward_guard",
                "type": "filter",
                "hook": "forward",
                "prio": -10,
                "policy": "accept",
            },
        ),
        (
            "rule",
            {
                **common,
                "chain": "forward_guard",
                "expr": [
                    match("iifname", "==", lan),
                    match("oifname", "!=", tunnel),
                    {"drop": None},
                ],
            },
        ),
        (
            "rule",
            {
                **common,
                "chain": "forward_guard",
                "expr": [
                    match("oifname", "==", lan),
                    match("iifname", "!=", tunnel),
                    {"drop": None},
                ],
            },
        ),
        (
            "rule",
            {
                **common,
                "chain": "forward_guard",
                "expr": [match("oifname", "==", lan), state, {"drop": None}],
            },
        ),
    ]
    if policy.masquerade_ipv4:
        expected.extend(
            [
                (
                    "chain",
                    {
                        **common,
                        "name": "vpn_nat",
                        "type": "nat",
                        "hook": "postrouting",
                        "prio": 90,
                        "policy": "accept",
                    },
                ),
                (
                    "rule",
                    {
                        **common,
                        "chain": "vpn_nat",
                        "expr": [
                            match("iifname", "==", lan),
                            match("oifname", "==", tunnel),
                            match("nfproto", "==", "ipv4"),
                            {"masquerade": None},
                        ],
                    },
                ),
            ]
        )
    if policy.protect_dns:
        expected.extend(dns_guard_inventory(lan, tunnel, family="inet", table="networkforge_vpn"))
    return matches_inventory(raw, expected)
