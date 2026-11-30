"""! @brief Common atomic nftables transaction backend."""

import subprocess


class FirewallError(RuntimeError):
    """! @brief Firewall operation could not be completed safely."""


def run_nft(rules: str) -> None:
    """! @brief Submit a single atomic nftables transaction.
    @param rules Ruleset to submit through standard input.
    """
    try:
        result = subprocess.run(
            ["nft", "-f", "-"],
            input=rules,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        raise FirewallError("Cannot execute nftables") from None
    if result.returncode:
        raise FirewallError("nftables transaction failed")
