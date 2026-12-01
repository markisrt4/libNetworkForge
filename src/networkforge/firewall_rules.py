"""! @brief Compatibility imports for firewall rules."""

from .firewall.rules import render_ipv4_masquerade, validate_interface

__all__ = ["render_ipv4_masquerade", "validate_interface"]
