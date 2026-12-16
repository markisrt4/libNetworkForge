"""! @brief Prevent multiple VPN supervisor instances on a dedicated host."""

import fcntl
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .vpn_provisioning import VpnProvisioningError


@contextmanager
def service_lock(directory: Path = Path("/run")) -> Iterator[None]:
    """! @brief Hold a nonblocking exclusive process lock for supervision.

    @param directory Directory used for private state or runtime resources.
    @return Context manager that holds the supervisor lock.
    """
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise VpnProvisioningError("Untrusted VPN service lock directory")
    path = directory / "networkforge-vpn.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
            or info.st_nlink != 1
        ):
            raise VpnProvisioningError("Untrusted VPN service lock")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise VpnProvisioningError("VPN supervisor already running") from exc
        yield
    finally:
        os.close(fd)
