"""! @brief Compatibility imports for DHCP config."""

from .dhcp.config import DhcpConfigError, render_dns_option

__all__ = ["DhcpConfigError", "render_dns_option"]
