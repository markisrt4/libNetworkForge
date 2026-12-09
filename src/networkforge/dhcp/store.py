"""! @brief Stage an owned dnsmasq fragment for a dedicated router host."""

import os
import stat
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from ..atomic_files import AtomicPublicationError, write_private_no_replace
from .config import DhcpConfigError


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
        """! @brief Publish a new fragment without replacing existing configuration.

        @param self DhcpFragmentStore instance.
        @param content Rendered dnsmasq content without the library ownership marker.
        @param owner UUID identifying the configuration owner.
        @return Path to the installed or already matching fragment.
        """
        path = self._path()
        expected = self._expected(content, owner)
        existing = self._read(path)
        if existing == expected:
            return path
        if existing is not None:
            raise DhcpConfigError("Conflicting DHCP configuration")
        try:
            write_private_no_replace(path, expected, prefix=".networkforge-dhcp-")
        except AtomicPublicationError as exc:
            raise DhcpConfigError(str(exc)) from exc
        self.verify(content, owner)
        return path

    def verify(self, content: str, owner: UUID) -> None:
        """! @brief Verify the exact owned fragment without modifying it.

        @param self DhcpFragmentStore instance.
        @param content Rendered dnsmasq content without the library ownership marker.
        @param owner UUID identifying the configuration owner.
        """
        if self._read(self._path()) != self._expected(content, owner):
            raise DhcpConfigError("DHCP configuration differs from verified plan")

    def remove(self, content: str, owner: UUID) -> None:
        """! @brief Remove only the exact owned fragment while DHCP is inactive.

        @param self DhcpFragmentStore instance.
        @param content Rendered dnsmasq content without the library ownership marker.
        @param owner UUID identifying the configuration owner.
        """
        self.verify(content, owner)
        self._path().unlink()
