"""! @brief Common exclusive nftables table management."""

import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from .nft_backend import FirewallError, run_nft


@dataclass(frozen=True, slots=True)
class NftTable:
    """! @brief Validated nftables table identity."""

    name: str
    family: str = "inet"

    def __post_init__(self) -> None:
        """! @brief Reject unsafe table identifiers."""
        if self.family not in {"inet", "ip", "ip6", "arp", "bridge", "netdev"}:
            raise ValueError("Invalid nftables family")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", self.name):
            raise ValueError("Invalid nftables table name")

    def read(self) -> str:
        """! @brief Inspect the table without modifying kernel state."""
        try:
            result = subprocess.run(
                ["nft", "--json", "--numeric", "list", "table", self.family, self.name],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            raise FirewallError("Cannot inspect nftables") from None
        if result.returncode:
            raise FirewallError("Cannot verify nftables table")
        return result.stdout

    def owned(self, rules: str, owner: UUID) -> str:
        """! @brief Insert a persistent kernel-visible owner marker."""
        header = f"table {self.family} {self.name} {{\n"
        if not rules.startswith(header):
            raise FirewallError("Ruleset does not match table identity")
        return rules.replace(header, header + f"    chain owner_{owner.hex} {{ }}\n", 1)

    def install(self, rules: str, runner: Callable[[str], None] = run_nft) -> None:
        """! @brief Create exclusively in one atomic transaction."""
        if not rules.startswith(f"table {self.family} {self.name} {{\n"):
            raise FirewallError("Ruleset does not match table identity")
        runner(f"create table {self.family} {self.name}\n" + rules)


def verify_table(reader: Callable[[], str], matches: Callable[[str], bool]) -> None:
    """! @brief Reject missing or modified table inventory."""
    if not matches(reader()):
        raise FirewallError("Firewall table does not match expected policy")
