"""! @brief Install an isolated VPN forwarding guard using nftables."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from uuid import UUID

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


def read_guard() -> str:
    """! @brief Read the dedicated table without modifying the firewall.
    @return Kernel-rendered nftables table.
    """
    try:
        result = subprocess.run(
            ["nft", "--numeric", "list", "table", "inet", "networkforge_vpn"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        raise FirewallError("Cannot inspect nftables") from None
    if result.returncode:
        raise FirewallError("Cannot verify VPN forwarding guard")
    return result.stdout


def owned_rules(policy: VpnForwardPolicy, owner: UUID) -> str:
    """! @brief Render a guard with an explicit managed owner marker.
    @param policy Forwarding policy.
    @param owner Persistent managed profile identifier.
    @return Expected table declaration.
    """
    return render_forward_guard(policy).replace(
        "table inet networkforge_vpn {\n",
        f'table inet networkforge_vpn {{\n    comment "networkforge:{owner}"\n',
        1,
    )


class OwnedForwardGuard:
    """! @brief Verify a dedicated guard against its complete expected declaration."""

    def __init__(
        self,
        runner: Callable[[str], None] = run_nft,
        reader: Callable[[], str] = read_guard,
    ) -> None:
        self._run = runner
        self._read = reader

    def verify(self, policy: VpnForwardPolicy, owner: UUID) -> None:
        """! @brief Reject missing, foreign or modified forwarding rules.
        @param policy Expected forwarding policy.
        @param owner Expected managed profile identifier.
        """
        expected = owned_rules(policy, owner)
        actual = self._read()
        if actual.split() != expected.split():
            raise FirewallError("VPN forwarding guard does not match expected policy")

    def install(self, policy: VpnForwardPolicy, owner: UUID) -> None:
        """! @brief Install exclusively and retain protection if verification fails.
        @param policy Forwarding policy.
        @param owner Persistent managed profile identifier.
        """
        self._run("create table inet networkforge_vpn\n" + owned_rules(policy, owner))
        self.verify(policy, owner)
