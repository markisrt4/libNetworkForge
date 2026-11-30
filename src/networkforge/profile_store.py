"""Install and remove exclusively managed NetworkManager keyfiles."""

import ctypes
import os
import stat
import tempfile
from contextlib import AbstractContextManager
from pathlib import Path

from .lifecycle_lock import lifecycle_lock
from .provisioning import ProvisioningError, profile_uuid, read_password, render_hotspot
from .router_config import RouterConfig
from .vpn_config import VpnProfileConfig
from .vpn_provisioning import read_private_config, vpn_profile_uuid
from .wireguard_keyfile import render_wireguard

DEFAULT_DIRECTORY = Path("/etc/NetworkManager/system-connections")
MARKER = "# Managed by libNetworkForge\n"


def _publish_no_replace(source: Path, destination: Path) -> None:
    """Publish atomically without replacing an existing destination."""
    link = getattr(os, "link", None)
    if link is not None:
        link(source, destination)
        return

    # Android Python omits hard links; Linux renameat2 provides equivalent
    # no-replace semantics without exposing a partially written keyfile.
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise ProvisioningError("Atomic no-replace publication is unavailable")
    rename.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    ]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(destination))


class ProfileStore:
    """Manage inactive hotspot keyfiles in a trusted directory."""

    def __init__(self, directory: Path = DEFAULT_DIRECTORY) -> None:
        self.directory = directory

    def lifecycle_lock(self) -> AbstractContextManager[None]:
        """Serialize lifecycle operations in the trusted profile directory."""
        self._check_directory()
        return lifecycle_lock(self.directory)

    def path_for(self, config: RouterConfig | VpnProfileConfig) -> Path:
        """Return the dedicated managed profile path."""
        identifier = (
            vpn_profile_uuid(config)
            if isinstance(config, VpnProfileConfig)
            else profile_uuid(config)
        )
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
        with os.fdopen(fd) as stream:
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

    def install(self, config: RouterConfig | VpnProfileConfig) -> Path:
        """Write a new profile atomically; reject changes to existing profiles."""
        self._check_directory()
        path = self.path_for(config)
        if isinstance(config, VpnProfileConfig):
            content = MARKER + render_wireguard(config, read_private_config(config.config_file))
        else:
            content = MARKER + render_hotspot(config, read_password(config.lan_wifi.password_file))
        existing = self._existing(path)
        if existing == content:
            return path
        if existing is not None:
            raise ProvisioningError("Remove the inactive managed profile before replacing it")
        fd, name = tempfile.mkstemp(prefix=".networkforge-", dir=self.directory)
        temporary = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            # Publish without replacing any file created concurrently.
            _publish_no_replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        return path

    def verify_vpn_content(self, config: VpnProfileConfig, content: str) -> None:
        """! @brief Verify installed keyfile against the private source snapshot."""
        self._check_directory()
        expected = MARKER + render_wireguard(config, content)
        if self._existing(self.path_for(config)) != expected:
            raise ProvisioningError("Installed VPN profile differs from source configuration")

    def remove(self, config: RouterConfig | VpnProfileConfig) -> bool:
        """Remove an owned keyfile; caller must first ensure it is inactive."""
        self._check_directory()
        path = self.path_for(config)
        if self._existing(path) is None:
            return False
        path.unlink()
        return True
