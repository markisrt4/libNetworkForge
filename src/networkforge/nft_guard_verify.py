"""! @brief Structural verification of the dedicated VPN firewall table."""

from typing import Any
from uuid import UUID

from .nft_inventory import matches_inventory
from .vpn_firewall import VpnForwardPolicy


def matches_guard(raw: str, policy: VpnForwardPolicy, owner: UUID) -> bool:
    """! @brief Check the complete managed table against expected JSON semantics."""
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
        for hook, key, op, interface in (
            ("input", "iifname", "==", lan),
            ("output", "oifname", "!=", tunnel),
        ):
            chain = f"dns_{hook}"
            expected.append(
                (
                    "chain",
                    {
                        **common,
                        "name": chain,
                        "type": "filter",
                        "hook": hook,
                        "prio": -10,
                        "policy": "accept",
                    },
                )
            )
            for protocol in ("udp", "tcp"):
                expected.append(
                    (
                        "rule",
                        {
                            **common,
                            "chain": chain,
                            "expr": [
                                match(key, op, interface),
                                {
                                    "match": {
                                        "left": {
                                            "payload": {"protocol": protocol, "field": "dport"}
                                        },
                                        "op": "==",
                                        "right": 53,
                                    }
                                },
                                {"drop": None},
                            ],
                        },
                    )
                )
    return matches_inventory(raw, expected)
