"""! @brief Install an isolated VPN forwarding guard using nftables."""

from __future__ import annotations

import subprocess
from collections.abc import Callable

from .vpn_firewall import VpnForwardPolicy, render_forward_guard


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


class NftForwardGuard:
    """! @brief Install a dedicated guard without flushing unrelated firewall rules."""

    def __init__(self, runner: Callable[[str], None] = run_nft) -> None:
        self._run = runner

    def install(self, policy: VpnForwardPolicy) -> None:
        """! @brief Create a new exclusive guard; reject an existing table.
        @param policy Protected forwarding configuration.
        """
        rules = render_forward_guard(policy)
        self._run("create table inet networkforge_vpn\n" + rules)
