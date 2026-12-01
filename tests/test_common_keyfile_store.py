"""Exercise common NetworkManager storage without router or VPN configuration."""

from pathlib import Path
from uuid import UUID

import pytest

from networkforge.keyfile_store import KeyfileStore
from networkforge.provisioning_error import ProvisioningError


def test_keyfile_lifecycle(tmp_path: Path) -> None:
    store = KeyfileStore(tmp_path)
    identifier = str(UUID(int=1))
    content = "[connection]\ntype=ethernet\n"
    with store.lifecycle_lock():
        path = store.install_keyfile(identifier, content)
        assert store.install_keyfile(identifier, content) == path
        assert store.verify_keyfile(identifier, content)
        assert not store.verify_keyfile(identifier, "different")
        with pytest.raises(ProvisioningError):
            store.install_keyfile(identifier, "different")
        assert store.remove_keyfile(identifier)
        assert not store.remove_keyfile(identifier)


def test_invalid_identifier(tmp_path: Path) -> None:
    store = KeyfileStore(tmp_path)
    with pytest.raises(ValueError):
        store.keyfile_path("../outside")
    assert not list(tmp_path.iterdir())
