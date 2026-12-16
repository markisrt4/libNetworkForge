"""! @brief Secure storage for rendered NetworkManager keyfiles."""

import os
import stat
from contextlib import AbstractContextManager
from pathlib import Path
from uuid import UUID

from .atomic_files import AtomicPublicationError, write_private_no_replace
from .lifecycle_lock import lifecycle_lock
from .provisioning_error import ProvisioningError

DEFAULT_DIRECTORY = Path("/etc/NetworkManager/system-connections")
MARKER = "# Managed by libNetworkForge\n"


class KeyfileStore:
    """! @brief Manage inactive NetworkManager keyfiles in a trusted directory."""

    def __init__(self, directory: Path = DEFAULT_DIRECTORY) -> None:
        """! @brief Retain the directory for managed NetworkManager keyfiles.

        @param self KeyfileStore instance.
        @param directory Trusted directory storing managed profiles.
        """
        self.directory = directory

    def lifecycle_lock(self) -> AbstractContextManager[None]:
        """! @brief Serialize lifecycle operations in the trusted profile directory.

        @param self KeyfileStore instance.
        @return Context manager holding the lock for the profile directory.
        """
        self._check_directory()
        return lifecycle_lock(self.directory)

    def keyfile_path(self, identifier: str) -> Path:
        """! @brief Return a managed keyfile path for a canonical UUID.

        @param self KeyfileStore instance.
        @param identifier Canonical UUID of the managed NetworkManager connection.
        @return Path for the UUID in the managed profile directory.
        @exception ProvisioningError If the identifier is invalid.
        """
        if str(UUID(identifier)) != identifier:
            raise ProvisioningError("Invalid profile identifier")
        return self.directory / f"networkforge-{identifier}.nmconnection"

    def _check_directory(self) -> None:
        info = self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise ProvisioningError(
                "Profile directory must be trusted and writable only by its owner"
            )

    def _existing(self, path: Path) -> str | None:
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
            ):
                raise ProvisioningError("Existing profile is not a private owned file")
            content = stream.read()
        if not content.startswith(MARKER):
            raise ProvisioningError("Refusing to modify an unmanaged profile")
        return content

    def install_keyfile(self, identifier: str, content: str) -> Path:
        """! @brief Publish rendered keyfile content without replacing existing profiles.

        @param self KeyfileStore instance.
        @param identifier Canonical UUID of the managed NetworkManager connection.
        @param content Rendered NetworkManager keyfile without the ownership marker.
        @return Path to the installed or already matching keyfile.
        """
        self._check_directory()
        path = self.keyfile_path(identifier)
        content = MARKER + content
        existing = self._existing(path)
        if existing == content:
            return path
        if existing is not None:
            raise ProvisioningError("Remove the inactive managed profile before replacing it")
        try:
            write_private_no_replace(path, content, prefix=".networkforge-")
        except AtomicPublicationError as exc:
            raise ProvisioningError(str(exc)) from exc
        return path

    def verify_keyfile(self, identifier: str, content: str) -> bool:
        """! @brief Compare an owned keyfile against rendered content.

        @param self KeyfileStore instance.
        @param identifier Canonical UUID of the managed NetworkManager connection.
        @param content Rendered NetworkManager keyfile without the ownership marker.
        @return Whether the existing managed keyfile matches the rendered content.
        """
        self._check_directory()
        return self._existing(self.keyfile_path(identifier)) == MARKER + content

    def remove_keyfile(self, identifier: str) -> bool:
        """! @brief Remove an owned keyfile; caller must ensure it is inactive.

        @param self KeyfileStore instance.
        @param identifier Canonical UUID of the managed NetworkManager connection.
        @return Whether an owned keyfile was removed.
        """
        self._check_directory()
        path = self.keyfile_path(identifier)
        if self._existing(path) is None:
            return False
        path.unlink()
        return True
