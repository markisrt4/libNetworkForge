"""! @brief Test native WireGuard key operations without hardware."""

import base64
import subprocess
from unittest.mock import patch

import pytest

from networkforge.vpn_provisioning import VpnProvisioningError
from networkforge.wireguard_keys import generate_key_pair, generate_preshared_key


def test_key_pair_uses_stdin() -> None:
    private = base64.b64encode(bytes([1]) * 32).decode("ascii")
    public = base64.b64encode(bytes([2]) * 32).decode("ascii")
    with patch("networkforge.wireguard_keys.subprocess.run") as run:
        run.side_effect = [
            subprocess.CompletedProcess(["wg", "genkey"], 0, private + "\n"),
            subprocess.CompletedProcess(["wg", "pubkey"], 0, public + "\n"),
        ]
        pair = generate_key_pair()
    assert pair.private_key == private
    assert pair.public_key == public
    assert private not in repr(pair)
    assert run.call_args.args[0] == ["wg", "pubkey"]
    assert run.call_args.kwargs["input"] == private + "\n"


def test_key_failure_redacts_stderr() -> None:
    with (
        patch("networkforge.wireguard_keys.subprocess.run") as run,
        pytest.raises(VpnProvisioningError, match="WireGuard key operation failed"),
    ):
        run.side_effect = subprocess.CalledProcessError(1, ["wg"], stderr="private material")
        generate_preshared_key()


def test_reject_malformed_key() -> None:
    with (
        patch("networkforge.wireguard_keys.subprocess.run") as run,
        pytest.raises(VpnProvisioningError),
    ):
        run.return_value = subprocess.CompletedProcess(["wg"], 0, "invalid")
        generate_preshared_key()
