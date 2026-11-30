"""! @brief Structural verification of the dedicated VPN firewall table."""

import json
from typing import Any
from uuid import UUID

from .vpn_firewall import VpnForwardPolicy


def matches_guard(raw: str, policy: VpnForwardPolicy, owner: UUID) -> bool:
    """! @brief Check the complete managed table against expected JSON semantics."""
    try:
        document = json.loads(raw)
    except ValueError:
        return False
    if not isinstance(document, dict) or not isinstance(document.get("nftables"), list):
        return False
    objects = []
    for item in document["nftables"]:
        if not isinstance(item, dict) or len(item) != 1:
            return False
        kind, value = next(iter(item.items()))
        if kind == "metainfo":
            continue
        if not isinstance(value, dict):
            return False
        objects.append((kind, {key: val for key, val in value.items() if key != "handle"}))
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
    # Set order is not semantically significant; rule order is.
    for kind, value in objects:
        if kind != "rule" or not isinstance(value.get("expr"), list):
            continue
        for expression in value["expr"]:
            if not isinstance(expression, dict):
                continue
            comparison = expression.get("match")
            if not isinstance(comparison, dict):
                continue
            right = comparison.get("right")
            if comparison.get("left") == {"meta": {"key": "nfproto"}} and right == 2:
                comparison["right"] = "ipv4"
                continue
            if comparison.get("left") == {"ct": {"key": "state"}} and right in (
                {"set": [2, 4]},
                {"set": [4, 2]},
            ):
                comparison["right"] = {"set": ["established", "related"]}
                continue
            if isinstance(right, dict) and isinstance(right.get("set"), list):
                members = right["set"]
                if all(isinstance(member, str) for member in members):
                    right["set"] = sorted(members)

    # Kernel lists all chains before rules; preserve order within each chain.
    def inventory(entries: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
        return sorted(
            entries, key=lambda entry: (entry[0], entry[1].get("chain", entry[1].get("name", "")))
        )

    return inventory(objects) == inventory(expected)
