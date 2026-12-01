"""Tests for common private configuration publication."""

import stat
from pathlib import Path

import pytest

from networkforge.atomic_files import write_private_no_replace


def test_private_publication(tmp_path: Path) -> None:
    destination = tmp_path / "settings.conf"
    write_private_no_replace(destination, "configuration\n", prefix=".stage-")
    assert destination.read_text(encoding="utf-8") == "configuration\n"
    assert stat.S_IMODE(destination.stat().st_mode) == 0o600
    assert list(tmp_path.iterdir()) == [destination]


def test_publication_preserves_existing_file(tmp_path: Path) -> None:
    destination = tmp_path / "settings.conf"
    write_private_no_replace(destination, "original", prefix=".stage-")
    with pytest.raises(FileExistsError):
        write_private_no_replace(destination, "replacement", prefix=".stage-")
    assert destination.read_text(encoding="utf-8") == "original"
    assert list(tmp_path.iterdir()) == [destination]
