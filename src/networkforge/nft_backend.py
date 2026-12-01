"""! @brief Compatibility imports for firewall backend."""

from .firewall.backend import FirewallError, run_nft

__all__ = ["FirewallError", "run_nft"]
