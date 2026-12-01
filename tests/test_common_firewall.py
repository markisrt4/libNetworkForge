"""Tests for common nftables table management."""

import json
from uuid import UUID

import pytest

from networkforge.nft_backend import FirewallError
from networkforge.nft_inventory import matches_inventory
from networkforge.nft_table import NftTable, verify_table


def test_owned_router_table() -> None:
    table = NftTable("networkforge_router")
    owner = UUID(int=1)
    rules = table.owned("table inet networkforge_router {\n}\n", owner)
    calls: list[str] = []
    table.install(rules, calls.append)
    assert calls == ["create table inet networkforge_router\n" + rules]
    assert f"chain owner_{owner.hex}" in rules


def test_wrong_table_rejected() -> None:
    calls: list[str] = []
    with pytest.raises(FirewallError):
        NftTable("router").install("table inet foreign {\n}\n", calls.append)
    assert not calls


@pytest.mark.parametrize("name", ["", "bad name", "router;flush"])
def test_invalid_table_name(name: str) -> None:
    with pytest.raises(ValueError):
        NftTable(name)


def test_inventory_rejects_foreign_objects() -> None:
    expected = [("table", {"family": "inet", "name": "router"})]
    raw = json.dumps({"nftables": [{"table": {"family": "inet", "name": "router", "handle": 1}}]})
    verify_table(lambda: raw, lambda value: matches_inventory(value, expected))
    with pytest.raises(FirewallError):
        verify_table(
            lambda: raw.replace("router", "foreign"),
            lambda value: matches_inventory(value, expected),
        )
