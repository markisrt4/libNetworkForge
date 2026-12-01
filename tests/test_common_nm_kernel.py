"""Test real NetworkManager lifecycle without Wi-Fi or VPN hardware."""

import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from networkforge.keyfile_store import KeyfileStore
from networkforge.nm_backend import (
    LifecycleError,
    NetworkManagerBackend,
    require_active_interface,
    require_owned_profile,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_NM_TESTS") != "1",
    reason="Explicit NetworkManager integration opt-in required",
)


def test_dummy_profile_lifecycle():
    if os.geteuid() != 0 or not shutil.which("nmcli"):
        pytest.fail("NetworkManager integration requires root and nmcli")
    identifier = str(uuid4())
    interface = "nf" + identifier[:8]
    backend = NetworkManagerBackend()
    store = KeyfileStore(Path("/run/NetworkManager/system-connections"))
    content = (
        f"[connection]\nid={interface}\nuuid={identifier}\n"
        f"type=dummy\ninterface-name={interface}\nautoconnect=false\n"
        "[dummy]\n\n[ipv4]\nmethod=manual\naddress1=192.0.2.1/32\n"
        "never-default=true\n\n[ipv6]\nmethod=disabled\n"
    )
    with store.lifecycle_lock():
        assert identifier not in backend._uuids()
        assert not Path(f"/sys/class/net/{interface}").exists()
        path = store.install_keyfile(identifier, content)
        try:
            backend.load_profile(
                identifier, path, existed=False, remove=lambda: store.remove_keyfile(identifier)
            )
            require_owned_profile(backend._filenames(identifier), path, store._existing)
            assert identifier not in backend._uuids(active=True)

            def verify():
                require_active_interface(
                    backend._active_devices(), identifier, interface, error="Wrong interface"
                )

            def reject():
                verify()
                raise LifecycleError("Injected verification failure")

            with pytest.raises(LifecycleError, match="Injected"):
                backend.activate_verified(identifier, interface, reject)
            assert identifier not in backend._uuids(active=True)
            backend.activate_verified(identifier, interface, verify)
            backend.deactivate(identifier, error="Dummy remains active")
            assert identifier not in backend._uuids(active=True)
        finally:
            if identifier in backend._uuids(active=True):
                backend.deactivate(identifier, error="Cleanup failed")
            if identifier in backend._uuids():
                require_owned_profile(backend._filenames(identifier), path, store._existing)
            store.remove_keyfile(identifier)
            backend.reload_removed_profile(identifier)
        assert not path.exists()
