"""! @brief Install an isolated VPN forwarding guard using nftables."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from .nft_backend import FirewallError, run_nft
from .nft_guard_verify import matches_guard
from .nft_table import NftTable, verify_table
from .vpn_firewall import VpnForwardPolicy, render_forward_guard

__all__ = [
    "FirewallError",
    "NftForwardGuard",
    "OwnedForwardGuard",
    "owned_rules",
    "read_guard",
    "run_nft",
]


_TABLE = NftTable("networkforge_vpn")


class NftForwardGuard:
    """! @brief Install a dedicated guard without flushing unrelated firewall rules."""

    def __init__(self, runner: Callable[[str], None] = run_nft) -> None:
        """! @brief Bind the forwarding guard to its nftables backend.

        @param self Instance performing the operation.
        @param runner Callback used to submit nftables commands.
        """
        self._run = runner

    def install(self, policy: VpnForwardPolicy) -> None:
        """! @brief Create a new exclusive guard; reject an existing table.
        @param policy Protected forwarding configuration.
        @param self Instance performing the operation.
        """
        rules = render_forward_guard(policy)
        _TABLE.install(rules, self._run)


def read_guard() -> str:
    """! @brief Read the dedicated table without modifying the firewall.
    @return Kernel-rendered nftables table.
    """
    return _TABLE.read()


def owned_rules(policy: VpnForwardPolicy, owner: UUID) -> str:
    """! @brief Render a guard with an explicit managed owner marker.
    @param policy Forwarding policy.
    @param owner Persistent managed profile identifier.
    @return Expected table declaration.
    """
    return _TABLE.owned(render_forward_guard(policy), owner)


class OwnedForwardGuard:
    """! @brief Verify a dedicated guard against its complete expected declaration."""

    def __init__(
        self,
        runner: Callable[[str], None] = run_nft,
        reader: Callable[[], str] = read_guard,
    ) -> None:
        """! @brief Bind the forwarding guard to its nftables backend.

        @param self Instance performing the operation.
        @param runner Callback used to submit nftables commands.
        @param reader Callback used to read the current nftables inventory.
        """
        self._run = runner
        self._read = reader

    def verify(self, policy: VpnForwardPolicy, owner: UUID) -> None:
        """! @brief Reject missing, foreign or modified forwarding rules.
        @param policy Expected forwarding policy.
        @param owner Expected managed profile identifier.
        @param self Instance performing the operation.
        """
        verify_table(self._read, lambda raw: matches_guard(raw, policy, owner))

    def install(self, policy: VpnForwardPolicy, owner: UUID) -> None:
        """! @brief Install exclusively and retain protection if verification fails.
        @param policy Forwarding policy.
        @param owner Persistent managed profile identifier.
        @param self Instance performing the operation.
        """
        _TABLE.install(owned_rules(policy, owner), self._run)
        self.verify(policy, owner)
