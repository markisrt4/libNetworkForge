"""! @brief Exercise exclusive VPN service locking."""

from pathlib import Path

import pytest

from networkforge.vpn_provisioning import VpnProvisioningError
from networkforge.vpn_service_lock import service_lock


def test_exclusive_lock(tmp_path: Path) -> None:
    with (
        service_lock(tmp_path),
        pytest.raises(VpnProvisioningError, match="already running"),
        service_lock(tmp_path),
    ):
        pytest.fail("Concurrent lock acquired")
    with service_lock(tmp_path):
        assert (tmp_path / "networkforge-vpn.lock").stat().st_mode & 0o777 == 0o600


def test_untrusted_directory(tmp_path: Path) -> None:
    tmp_path.chmod(0o777)
    with pytest.raises(VpnProvisioningError, match="directory"), service_lock(tmp_path):
        pytest.fail("Untrusted directory accepted")


def test_untrusted_file(tmp_path: Path) -> None:
    path = tmp_path / "networkforge-vpn.lock"
    path.touch()
    path.chmod(0o644)
    with (
        pytest.raises(VpnProvisioningError, match="Untrusted VPN service lock"),
        service_lock(tmp_path),
    ):
        pytest.fail("Untrusted file accepted")
