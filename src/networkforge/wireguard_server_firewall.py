"""! @brief WireGuard binding for the shared server firewall."""

from .firewall.table import NftTable
from .vpn_server_firewall import ServerFirewall as _ServerFirewall
from .vpn_server_firewall import render_udp_server_firewall
from .wireguard_server_state import WireGuardServerState


def render_server_firewall(table: NftTable, state: WireGuardServerState) -> str:
    """! @brief Render WireGuard listener and tunnel policy."""
    return render_udp_server_firewall(table, state.config, state.access)


class ServerFirewall(_ServerFirewall):
    """! @brief Bind the shared nftables table to WireGuard state."""

    def install(self, state: WireGuardServerState) -> str:
        """! @brief Install WireGuard policy before bringing up the listener."""
        return self.install_rules(render_server_firewall(self.table, state))
