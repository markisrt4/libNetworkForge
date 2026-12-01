"""! @brief Stage an owned dnsmasq fragment for a dedicated router host."""

import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from .atomic_files import AtomicPublicationError, publish_no_replace
from .dhcp_config import DhcpConfigError


@dataclass(frozen=True, slots=True)
class DhcpFragmentStore:
    """! @brief Manage a single dedicated-host DHCP DNS fragment under caller lock."""

    directory: Path
    dedicated_host: bool = False
    filename: str = "networkforge-dhcp.conf"

    def _path(self) -> Path:
        if not self.dedicated_host:
            raise DhcpConfigError("Shared DHCP configuration requires a dedicated host")
        info = self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise DhcpConfigError("Untrusted DHCP configuration directory")
        if Path(self.filename).name != self.filename or not self.filename.endswith(".conf"):
            raise DhcpConfigError("Invalid DHCP fragment filename")
        return self.directory / self.filename

    def _expected(self, content: str, owner: UUID) -> str:
        return f"# Managed by libNetworkForge: {owner}\n" + content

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
                raise DhcpConfigError("Untrusted DHCP configuration file")
            return stream.read(4097)

    def install(self, content: str, owner: UUID) -> Path:
        """! @brief Publish a new fragment without replacing existing configuration."""
        path = self._path()
        expected = self._expected(content, owner)
        existing = self._read(path)
        if existing == expected:
            return path
        if existing is not None:
            raise DhcpConfigError("Conflicting DHCP configuration")
        fd, name = tempfile.mkstemp(prefix=".networkforge-dhcp-", dir=self.directory)
        temporary = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(expected)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                publish_no_replace(temporary, path)
            except AtomicPublicationError as exc:
                raise DhcpConfigError(str(exc)) from exc
        finally:
            temporary.unlink(missing_ok=True)
        self.verify(content, owner)
        return path

    def verify(self, content: str, owner: UUID) -> None:
        """! @brief Verify the exact owned fragment without modifying it."""
        if self._read(self._path()) != self._expected(content, owner):
            raise DhcpConfigError("DHCP configuration differs from verified plan")

    def remove(self, content: str, owner: UUID) -> None:
        """! @brief Remove only the exact owned fragment while DHCP is inactive."""
        self.verify(content, owner)
        self._path().unlink()
