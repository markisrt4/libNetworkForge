"""Enforce dependency boundaries for shared networking primitives."""

import ast
from pathlib import Path

import pytest

COMMON = (
    "atomic_files",
    "dhcp_config",
    "dhcp/config",
    "dhcp/runtime",
    "dhcp/store",
    "dhcp_runtime",
    "dhcp_store",
    "dns_config",
    "dns/config",
    "dns_firewall",
    "dns/firewall",
    "dns_resolver_if",
    "dns/resolver_if",
    "firewall_rules",
    "firewall/backend",
    "firewall/inventory",
    "firewall/rules",
    "firewall/table",
    "nft_backend",
    "nft_inventory",
    "nft_table",
    "platform_capabilities",
    "platform/capabilities",
    "routing/backend",
    "routing/executor",
    "routing/plan",
    "routing/verify",
    "routing_backend",
    "routing_executor",
    "routing_plan",
    "routing_verify",
)
SOURCE = Path(__file__).resolve().parents[1] / "src" / "networkforge"


@pytest.mark.parametrize("module", COMMON)
def test_common_dependencies(module: str) -> None:
    tree = ast.parse((SOURCE / f"{module}.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.append(node.module)
            if node.module in (None, "networkforge"):
                names.extend(alias.name for alias in node.names)
        for name in names:
            parts = name.split(".")
            assert not any(
                part.startswith(("vpn_", "wireguard_", "openvpn_"))
                or part
                in {"profile_store", "profile_lifecycle", "nft_forward_guard", "nft_guard_verify"}
                for part in parts
            ), f"{module} imports policy-specific module {name}"
