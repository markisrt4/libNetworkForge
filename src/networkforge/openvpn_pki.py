"""! @brief Private OpenVPN CA and certificate issuance using OpenSSL."""

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from .vpn_provisioning import VpnProvisioningError, read_private_config


@dataclass(frozen=True, slots=True)
class Certificate:
    """! @brief PEM certificate and its private key."""

    pem: str
    key: str = field(repr=False)


def _run(directory: Path, *args: str) -> None:
    try:
        subprocess.run(
            args,
            cwd=directory,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
            timeout=30,
            umask=0o077,
        )
    except (OSError, subprocess.SubprocessError):
        raise VpnProvisioningError(f"{args[0]} credential operation failed") from None


def _read(directory: Path, stem: str) -> Certificate:
    return Certificate(
        read_private_config(directory / f"{stem}.crt"),
        read_private_config(directory / f"{stem}.key"),
    )


def create_authority(parent: Path) -> tuple[Certificate, str]:
    """! @brief Generate a dedicated CA and TLS control-channel key.

    @param parent Private directory for temporary credential files.
    @return CA certificate and key together with the control-channel secret.
    """
    with TemporaryDirectory(prefix=".pki-", dir=parent) as temporary:
        directory = Path(temporary)
        _run(
            directory,
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-sha256",
            "-days",
            "3650",
            "-subj",
            "/CN=NetworkForge OpenVPN CA",
            "-addext",
            "basicConstraints=critical,CA:TRUE,pathlen:0",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign",
            "-keyout",
            "ca.key",
            "-out",
            "ca.crt",
        )
        _run(directory, "openvpn", "--genkey", "secret", "tls.key")
        return _read(directory, "ca"), read_private_config(directory / "tls.key")


def issue_certificate(
    parent: Path, authority: Certificate, identity: str, *, server: bool
) -> Certificate:
    """! @brief Issue an EC leaf with a random serial and role-specific key usage.

    @param parent Private directory for temporary credential files.
    @param authority CA certificate and signing key.
    @param identity Certificate common name.
    @param server Whether to issue a server certificate.
    @return Signed leaf certificate and private key.
    """
    if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", identity):
        raise ValueError("Invalid OpenVPN certificate common name")
    with TemporaryDirectory(prefix=".pki-", dir=parent) as temporary:
        directory = Path(temporary)
        for name, content in (("ca.crt", authority.pem), ("ca.key", authority.key)):
            path = directory / name
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as stream:
                stream.write(content)
        usage = "serverAuth" if server else "clientAuth"
        (directory / "extensions").write_text(
            "basicConstraints=critical,CA:FALSE\n"
            f"keyUsage=critical,digitalSignature\nextendedKeyUsage={usage}\n",
            encoding="ascii",
        )
        _run(
            directory,
            "openssl",
            "req",
            "-new",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-sha256",
            "-subj",
            f"/CN={identity}",
            "-keyout",
            "leaf.key",
            "-out",
            "leaf.csr",
        )
        _run(
            directory,
            "openssl",
            "x509",
            "-req",
            "-in",
            "leaf.csr",
            "-CA",
            "ca.crt",
            "-CAkey",
            "ca.key",
            "-days",
            "365",
            "-sha256",
            "-extfile",
            "extensions",
            "-out",
            "leaf.crt",
        )
        return _read(directory, "leaf")
