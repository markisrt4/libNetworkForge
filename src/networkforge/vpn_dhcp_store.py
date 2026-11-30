"""! @brief Stage an owned dnsmasq fragment for a dedicated router host."""

import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from .profile_store import _publish_no_replace
from .vpn_client_plan import ClientPlan
from .vpn_dhcp import render_dhcp_dns
from .vpn_provisioning import VpnProvisioningError


@dataclass(frozen=True, slots=True)
class DhcpDnsStore:
    """! @brief Manage a single dedicated-host DHCP DNS fragment under caller lock."""

    directory: Path
    dedicated_host: bool = False

    def _path(self) -> Path:
        if not self.dedicated_host:
            raise VpnProvisioningError("Shared DHCP configuration requires a dedicated host")
        info = self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise VpnProvisioningError("Untrusted DHCP configuration directory")
        return self.directory / "networkforge-vpn.conf"

    def _expected(self, plan: ClientPlan, owner: UUID) -> str:
        return f"# Managed by libNetworkForge: {owner}\n" + render_dhcp_dns(plan)

    def _read(self, path: Path) -> str | None:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or info.st_mode & 0o077
                or info.st_nlink != 1
            ):
                raise VpnProvisioningError("Untrusted DHCP configuration file")
            return stream.read(4097)

    def install(self, plan: ClientPlan, owner: UUID) -> Path:
        """! @brief Publish a new fragment without replacing existing configuration."""
        path = self._path()
        expected = self._expected(plan, owner)
        existing = self._read(path)
        if existing == expected:
            return path
        if existing is not None:
            raise VpnProvisioningError("Conflicting DHCP configuration")
        fd, name = tempfile.mkstemp(prefix=".networkforge-dhcp-", dir=self.directory)
        temporary = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(expected)
                stream.flush()
                os.fsync(stream.fileno())
            _publish_no_replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        self.verify(plan, owner)
        return path

    def verify(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Verify the exact owned fragment without modifying it."""
        if self._read(self._path()) != self._expected(plan, owner):
            raise VpnProvisioningError("DHCP configuration differs from verified plan")

    def remove(self, plan: ClientPlan, owner: UUID) -> None:
        """! @brief Remove only the exact owned fragment while DHCP is inactive."""
        self.verify(plan, owner)
        self._path().unlink()
