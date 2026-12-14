"""Check that reusable application modules do not import products."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_shared_modules_do_not_import_products() -> None:
    """Keep product composition outside shared Python modules."""
    for directory in ("backend", "simulation"):
        for path in (ROOT / directory).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Import):
                    assert all(alias.name.split(".")[0] != "products" for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    assert (node.module or "").split(".")[0] != "products"


def test_shared_internet_adapter_matches_portal() -> None:
    """Prevent the static portal distribution copy from drifting."""
    shared = (ROOT / "clients/javascript/internet-api.js").read_text().strip()
    portal = (ROOT / "products/impact-vpn/web/internet-api.js").read_text()
    assert portal.split("\nif (location.protocol")[0].strip() == shared


def test_semantic_client_distribution() -> None:
    """Check the deployed client matches its shared source."""
    shared = ROOT / "clients/javascript/networkforge-client.js"
    portal = ROOT / "products/impact-vpn/web/networkforge-client.js"
    assert shared.read_bytes() == portal.read_bytes()


def test_views_do_not_use_http_transport() -> None:
    """Keep HTTP handling out of the three administration views."""
    for name in ("internet.js", "session.js", "status.js"):
        source = (ROOT / "products/impact-vpn/web" / name).read_text()
        assert "/api/v1/" not in source
        assert "response.status" not in source
        assert "response.json(" not in source


def test_application_services_do_not_import_http() -> None:
    """Prevent application services from depending on HTTP adapters."""
    for name in ("internet_service.py", "session_service.py"):
        tree = ast.parse((ROOT / "backend" / name).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert node.module not in {"http", "sessions", "internet", "wsgi"}
            elif isinstance(node, ast.Import):
                assert all(alias.name.split(".")[0] != "http" for alias in node.names)


def test_layer_imports():
    """Inspect nested imports, including aliases, in each package."""
    for folder, forbidden in {
        "src/networkforge": {
            "products",
            "backend",
            "simulation",
            "flask",
            "fastapi",
            "django",
            "starlette",
        },
        "backend": {"products", "simulation"},
        "simulation": {"products", "dbus", "subprocess", "socket", "ctypes", "os"},
    }.items():
        for path in (ROOT / folder).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Import):
                    assert not forbidden.intersection(
                        alias.name.split(".")[0] for alias in node.names
                    ), path
                if isinstance(node, ast.ImportFrom):
                    assert node.level or (node.module or "").split(".")[0] not in forbidden, path
                    if folder == "simulation":
                        assert not {
                            "Wireless",
                            "Controller",
                            "scan_upstream",
                            "run_nmcli",
                        }.intersection(a.name for a in node.names)


def test_live_socket_rejects_simulation():
    from unittest.mock import patch

    import pytest

    from backend.internet import exchange

    with patch("backend.internet.socket.socket") as factory:
        client = factory.return_value.__enter__.return_value
        client.makefile.return_value.__enter__.return_value.readline.return_value = (
            b'{"simulation":true,"protection":"protected"}'
        )
        with pytest.raises(ValueError):
            exchange({"action": "status"})
