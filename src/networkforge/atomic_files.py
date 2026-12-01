"""! @brief Shared atomic filesystem publication primitives."""

import ctypes
import os
from pathlib import Path


class AtomicPublicationError(RuntimeError):
    """! @brief Atomic publication is unsupported by the host."""


def publish_no_replace(source: Path, destination: Path) -> None:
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

