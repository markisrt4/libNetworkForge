"""! @brief Compatibility imports for firewall table."""

from .firewall.table import NftTable, verify_table

__all__ = ["NftTable", "verify_table"]
