"""Initialize and verify one local administrator credential."""

import argparse
import errno
import fcntl
import getpass
import hashlib
import hmac
import os
import secrets
import stat
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

_SALT_BYTES = 16
_DIGEST_BYTES = 32


def _digest(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**15,
        r=8,
        p=1,
        maxmem=64 * 1024**2,
        dklen=_DIGEST_BYTES,
    )


@dataclass(frozen=True, repr=False)
class Credential:
    """Private fixed-length salt and scrypt digest."""

    salt: bytes
    digest: bytes

    def verify(self, password: str) -> bool:
        """Check a bounded UTF-8 credential."""
        try:
            if len(password.encode("utf-8")) > 1024:
                return False
            return hmac.compare_digest(_digest(password, self.salt), self.digest)
        except UnicodeError:
            return False

    @classmethod
    def load(cls, path: Path) -> "Credential":
        """Load a private, regular credential file without following symlinks."""
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise ValueError("Credential file must be private and regular")
            value = stream.read(_SALT_BYTES + _DIGEST_BYTES + 1)
        if len(value) != _SALT_BYTES + _DIGEST_BYTES:
            raise ValueError("Invalid credential file")
        return cls(value[:_SALT_BYTES], value[_SALT_BYTES:])


def initialize(path: Path, password: str) -> None:
    """Publish the initial credential atomically, preserving an existing file."""
    if len(password) < 16 or len(password.encode("utf-8")) > 1024:
        raise ValueError("Use at least 16 characters and at most 1024 UTF-8 bytes")
    parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(parent)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("Credential directory must be private and owned by the current user")
        fcntl.flock(parent, fcntl.LOCK_EX)
        try:
            path.lstat()
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), path)

        salt = secrets.token_bytes(_SALT_BYTES)
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(salt + _digest(password, salt))
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temporary, path)
                os.fsync(parent)
            finally:
                temporary.unlink(missing_ok=True)
    finally:
        os.close(parent)


def main() -> None:
    """Prompt locally without echo and create the first credential."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("credential_file", type=Path)
    args = parser.parse_args()
    password = getpass.getpass("New administrator password: ")
    if password != getpass.getpass("Confirm administrator password: "):
        parser.error("Passwords did not match")
    try:
        initialize(args.credential_file, password)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
