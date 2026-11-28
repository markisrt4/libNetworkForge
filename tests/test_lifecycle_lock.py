"""Verify lifecycle lock exclusion and recovery."""

from pathlib import Path

import pytest

from networkforge.lifecycle_lock import lifecycle_lock
from networkforge.provisioning import ProvisioningError


def test_lock_excludes_second_owner(tmp_path: Path) -> None:
    with lifecycle_lock(tmp_path):
        with pytest.raises(ProvisioningError, match="Another lifecycle"):
            with lifecycle_lock(tmp_path):
                pytest.fail("Unexpected lock acquisition")
    with lifecycle_lock(tmp_path):
        assert (tmp_path / ".networkforge-lifecycle.lock").is_file()


def test_lock_releases_on_error(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError):
        with lifecycle_lock(tmp_path):
            raise RuntimeError("operation failed")
    with lifecycle_lock(tmp_path):
        pass


def test_lock_rejects_symlink(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.touch()
    (tmp_path / ".networkforge-lifecycle.lock").symlink_to(target)
    with pytest.raises(OSError):
        with lifecycle_lock(tmp_path):
            pytest.fail("Unexpected lock acquisition")
