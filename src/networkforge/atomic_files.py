"""! @brief Shared atomic filesystem publication primitives."""

import ctypes
import os
import tempfile
from pathlib import Path


class AtomicPublicationError(RuntimeError):
    """! @brief Atomic publication is unsupported by the host."""


def publish_no_replace(source: Path, destination: Path) -> None:
    """! @brief Publish atomically without replacing an existing destination.

    @param source Staged file on the destination filesystem.
    @param destination Final path, which must be absent for publication.
    @exception AtomicPublicationError If atomic no-replace publication is unavailable.
    @exception OSError If publication fails, including when the destination already exists.
    """
    link = getattr(os, "link", None)
    if link is not None:
        link(source, destination)
        return

    # Android Python omits hard links; Linux renameat2 provides equivalent
    # no-replace semantics without exposing a partially written keyfile.
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise AtomicPublicationError("Atomic no-replace publication is unavailable")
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


def write_private_no_replace(destination: Path, content: str, *, prefix: str) -> None:
    """! @brief Publish private UTF-8 content without replacing an existing file.

    @param destination Final path, which must be absent for publication.
    @param content Text to encode as UTF-8 in the private file.
    @param prefix Prefix for the temporary filename in the destination directory.
    """
    fd, name = tempfile.mkstemp(prefix=prefix, dir=destination.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        publish_no_replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def replace_private(destination: Path, content: str) -> None:
    """! @brief Atomically replace an owned file in a trusted directory and sync it.

    @param destination Path to publish the output.
    @param content Configuration text, which may contain private credentials.
    """
    fd, name = tempfile.mkstemp(prefix=".networkforge-", dir=destination.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
        directory = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)
