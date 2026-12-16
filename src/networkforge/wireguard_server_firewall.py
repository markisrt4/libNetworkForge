"""! @brief WireGuard binding for the shared server firewall."""

from .firewall.table import NftTable
from .vpn_server_firewall import ServerFirewall as _ServerFirewall
from .vpn_server_firewall import render_udp_server_firewall
from .wireguard_server_state import WireGuardServerState


def render_server_firewall(table: NftTable, state: WireGuardServerState) -> str:
    """! @brief Render WireGuard listener and tunnel policy.

    @param table Owned nftables table for the server.
    @param state Current persistent server state.
    @return nftables rules for the WireGuard listener and tunnel.
    """
    return render_udp_server_firewall(table, state.config, state.access)


class ServerFirewall(_ServerFirewall):
    """! @brief Bind the shared nftables table to WireGuard state."""

    def install(self, state: WireGuardServerState) -> str:
        """! @brief Install WireGuard policy before bringing up the listener.

        @param self Instance performing the operation.
        @param state Current persistent server state.
        @return Fingerprint of the installed WireGuard firewall.
        """
        return self.install_rules(render_server_firewall(self.table, state))
