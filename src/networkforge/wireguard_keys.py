"""! @brief Generate WireGuard credentials without exposing secrets in arguments."""

import base64
import binascii
import subprocess
from dataclasses import dataclass, field

from .vpn_provisioning import VpnProvisioningError


@dataclass(frozen=True, slots=True)
class WireGuardKeyPair:
    """! @brief WireGuard key pair with private material excluded from repr."""

    private_key: str = field(repr=False)
    public_key: str


def _run_key_command(operation: str, secret: str | None = None) -> str:
    try:
        result = subprocess.run(
            ["wg", operation],
            input=None if secret is None else secret + "\n",
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        value = result.stdout.strip()
        decoded = base64.b64decode(value, validate=True)
        if len(decoded) != 32 or base64.b64encode(decoded).decode("ascii") != value:
            raise ValueError("Invalid key")
    except (OSError, subprocess.SubprocessError, ValueError, binascii.Error):
        raise VpnProvisioningError("WireGuard key operation failed") from None
    return value


def generate_key_pair() -> WireGuardKeyPair:
    """! @brief Generate a private key and derive its public key.

    @return WireGuard private key and derived public key.
    """
    private_key = _run_key_command("genkey")
    return WireGuardKeyPair(private_key, _run_key_command("pubkey", private_key))


def generate_preshared_key() -> str:
    """! @brief Generate a WireGuard preshared key.

    @return Generated WireGuard preshared secret.
    """
    return _run_key_command("genpsk")
