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
