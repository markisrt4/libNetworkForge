"""Shared fixtures for filesystem-backed VPN server tests."""

from pathlib import Path

import pytest

from networkforge import vpn_server_store


@pytest.fixture
def server_state_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Exercise real trust checks inside pytest's private directory."""
    directory = tmp_path.resolve()
    outside_fixture = frozenset(directory.parents)
    require_parent = vpn_server_store._require_trusted_parent

    def require_fixture_parent(parent: Path) -> None:
        # Android app directories and custom pytest bases have host-specific ancestors.
        if parent not in outside_fixture:
            require_parent(parent)

    monkeypatch.setattr(vpn_server_store, "_require_trusted_parent", require_fixture_parent)
    return directory
