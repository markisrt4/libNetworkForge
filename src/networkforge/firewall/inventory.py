"""! @brief Compare complete nftables inventories while preserving rule order."""

import json
from typing import Any


def matches_inventory(raw: str, expected: list[tuple[str, dict[str, Any]]]) -> bool:
    """! @brief Compare observed kernel JSON with a caller-supplied inventory.

    @param raw JSON inventory read from nftables.
    @param expected Expected nftables objects and their semantic attributes.
    @return Whether the observed and expected inventories match.
    """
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
