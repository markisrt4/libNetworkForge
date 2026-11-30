"""Tests for ownership and verification of the VPN forwarding guard."""

import json
from uuid import UUID

import pytest

from networkforge.nft_forward_guard import FirewallError, OwnedForwardGuard
from networkforge.vpn_firewall import VpnForwardPolicy

OWNER = UUID(int=1)
POLICY = VpnForwardPolicy("wlan0", "wg0")


def observed() -> str:
    common = {"family": "inet", "table": "networkforge_vpn"}

    def match(key: str, op: str, right: str) -> dict[str, object]:
        return {"match": {"left": {"meta": {"key": key}}, "op": op, "right": right}}

    expressions = [
        [match("iifname", "==", "wlan0"), match("oifname", "!=", "wg0"), {"drop": None}],
        [match("oifname", "==", "wlan0"), match("iifname", "!=", "wg0"), {"drop": None}],
        [
            match("oifname", "==", "wlan0"),
            {
                "match": {
                    "left": {"ct": {"key": "state"}},
                    "op": "!=",
                    "right": {"set": ["related", "established"]},
                }
            },
            {"drop": None},
        ],
    ]
    return json.dumps(
        {
            "nftables": [
                {"metainfo": {"json_schema_version": 1}},
                {
                    "table": {
                        "family": "inet",
                        "name": "networkforge_vpn",
                        "handle": 1,
                    }
                },
                {"chain": {**common, "name": f"owner_{OWNER.hex}"}},
                {
                    "chain": {
                        **common,
                        "name": "forward_guard",
                        "type": "filter",
                        "hook": "forward",
                        "prio": -10,
                        "policy": "accept",
                    }
                },
                *[
                    {"rule": {**common, "chain": "forward_guard", "expr": expr}}
                    for expr in expressions
                ],
            ]
        }
    )


def test_install_verifies() -> None:
    calls: list[str] = []
    guard = OwnedForwardGuard(calls.append, observed)
    guard.install(POLICY, OWNER)
    assert len(calls) == 1
    assert f"owner_{OWNER.hex}" in calls[0]


@pytest.mark.parametrize(
    "actual",
    [
        "",
        observed().replace(OWNER.hex, UUID(int=2).hex),
        observed().replace("drop", "accept", 1),
        observed().replace("-10", "10"),
        observed().replace("wg0", "eth0"),
    ],
)
def test_mismatch_retains_guard(actual: str) -> None:
    calls: list[str] = []
    guard = OwnedForwardGuard(calls.append, lambda: actual)
    with pytest.raises(FirewallError, match="does not match"):
        guard.install(POLICY, OWNER)
    assert len(calls) == 1
    assert "delete" not in calls[0]


def test_read_failure_retains_guard() -> None:
    calls: list[str] = []

    def read() -> str:
        raise FirewallError("Cannot inspect nftables")

    with pytest.raises(FirewallError):
        OwnedForwardGuard(calls.append, read).install(POLICY, OWNER)
    assert len(calls) == 1


@pytest.mark.parametrize("bits", [[2, 4], [4, 2]])
def test_numeric_state(bits: list[int]) -> None:
    raw = observed().replace('{"set": ["related", "established"]}', json.dumps({"set": bits}))
    OwnedForwardGuard(reader=lambda: raw).verify(POLICY, OWNER)


@pytest.mark.parametrize("expression", [{"|": [2, 4]}, {"set": [2, 8]}])
def test_wrong_numeric_state(expression: dict[str, list[int]]) -> None:
    raw = observed().replace('{"set": ["related", "established"]}', json.dumps(expression))
    with pytest.raises(FirewallError):
        OwnedForwardGuard(reader=lambda: raw).verify(POLICY, OWNER)


def test_ipv4_nat_requires_exact_interfaces() -> None:
    policy = VpnForwardPolicy("wlan0", "wg0", masquerade_ipv4=True)
    document = json.loads(observed())
    common = {"family": "inet", "table": "networkforge_vpn"}
    document["nftables"].extend(
        [
            {
                "chain": {
                    **common,
                    "name": "vpn_nat",
                    "type": "nat",
                    "hook": "postrouting",
                    "prio": 90,
                    "policy": "accept",
                }
            },
            {
                "rule": {
                    **common,
                    "chain": "vpn_nat",
                    "expr": [
                        {"match": {"left": {"meta": {"key": key}}, "op": "==", "right": value}}
                        for key, value in (
                            ("iifname", "wlan0"),
                            ("oifname", "wg0"),
                            ("nfproto", "ipv4"),
                        )
                    ]
                    + [{"masquerade": None}],
                }
            },
        ]
    )
    raw = json.dumps(document)
    calls: list[str] = []
    OwnedForwardGuard(calls.append, lambda: raw).install(policy, OWNER)
    assert 'iifname "wlan0" oifname "wg0" meta nfproto ipv4 masquerade' in calls[0]
    with pytest.raises(FirewallError):
        OwnedForwardGuard(reader=observed).verify(policy, OWNER)
    with pytest.raises(FirewallError):
        OwnedForwardGuard(reader=lambda: raw.replace('"wg0"', '"eth0"')).verify(policy, OWNER)


@pytest.mark.parametrize(("protocol", "valid"), [(2, True), (10, False), ("ipv6", False)])
def test_numeric_nat_protocol(protocol: int | str, valid: bool) -> None:
    policy = VpnForwardPolicy("wlan0", "wg0", masquerade_ipv4=True)
    document = json.loads(observed())
    common = {"family": "inet", "table": "networkforge_vpn"}
    document["nftables"].extend(
        [
            {
                "chain": {
                    **common,
                    "name": "vpn_nat",
                    "type": "nat",
                    "hook": "postrouting",
                    "prio": 90,
                    "policy": "accept",
                }
            },
            {
                "rule": {
                    **common,
                    "chain": "vpn_nat",
                    "expr": [
                        {"match": {"left": {"meta": {"key": key}}, "op": "==", "right": value}}
                        for key, value in (
                            ("iifname", "wlan0"),
                            ("oifname", "wg0"),
                            ("nfproto", protocol),
                        )
                    ]
                    + [{"masquerade": None}],
                }
            },
        ]
    )
    guard = OwnedForwardGuard(reader=lambda: json.dumps(document))
    if valid:
        guard.verify(policy, OWNER)
    else:
        with pytest.raises(FirewallError):
            guard.verify(policy, OWNER)
