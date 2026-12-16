"""! @brief Process-level serialization for managed profile operations."""

import fcntl
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .provisioning_error import ProvisioningError


class LifecycleBusy(ProvisioningError):
    """! @brief Another process holds the managed lifecycle lock."""


@contextmanager
def lifecycle_lock(directory: Path) -> Iterator[None]:
    """! @brief Acquire a private nonblocking lock; retain the inode after release.

    @param directory Trusted directory storing managed profiles.
    @return Context manager that releases the lock on exit.
    """
    path = directory / ".networkforge-lifecycle.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ProvisioningError("Lifecycle lock is not a private owned file")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise LifecycleBusy("Another lifecycle operation is running") from error
        yield
    finally:
        os.close(fd)
