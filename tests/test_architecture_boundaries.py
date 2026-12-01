"""Prevent shared networking infrastructure from depending on VPN policy."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "src" / "networkforge"
PACKAGES = ("dhcp", "dns", "firewall", "routing")
MODULES = (
    "atomic_files",
    "keyfile_store",
    "lifecycle_lock",
    "nm_backend",
    "provisioning_error",
    "dhcp_config",
    "dhcp_runtime",
    "dhcp_store",
    "dns_config",
    "dns_firewall",
    "dns_resolver_if",
    "firewall_rules",
    "nft_backend",
    "nft_inventory",
    "nft_table",
    "routing_backend",
    "routing_executor",
    "routing_plan",
    "routing_verify",
)


def forbidden(module: str) -> bool:
    """Identify VPN implementation modules, including compatibility aliases."""
    parts = module.split(".")
    if parts[0] == "networkforge":
        parts = parts[1:]
    return bool(parts) and (
        parts[0].startswith(("vpn_", "wireguard_", "nft_forward_guard", "nft_guard_verify"))
        or parts[0] in {"vpn", "wireguard"}
    )


def violations(source: str) -> list[str]:
    """Inspect static imports, including imports nested inside functions."""
    result = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            result.extend(alias.name for alias in node.names if forbidden(alias.name))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if forbidden(module):
                result.append(module)
            elif module in {"", "networkforge"}:
                result.extend(alias.name for alias in node.names if forbidden(alias.name))
    return result


def test_common_dependencies() -> None:
    paths = [ROOT / f"{module}.py" for module in MODULES]
    for package in PACKAGES:
        package_paths = sorted((ROOT / package).rglob("*.py"))
        assert package_paths, f"Missing common package: {package}"
        paths.extend(package_paths)
    failures = [
        f"{path.relative_to(ROOT)}: {module}"
        for path in paths
        for module in violations(path.read_text(encoding="utf-8"))
    ]
    assert not failures, "\n".join(failures)


@pytest.mark.parametrize(
    "source",
    [
        "from ..vpn_config import VpnProfileConfig",
        "from networkforge import vpn_firewall",
        "import networkforge.wireguard_config",
        "from . import nft_forward_guard",
        "def run():\n    from networkforge.vpn_client_plan import ClientPlan",
    ],
)
def test_detects_forbidden_imports(source: str) -> None:
    assert violations(source)


def test_allows_common_imports() -> None:
    assert not violations("from ..routing import plan\nimport networkforge.nm_backend")
