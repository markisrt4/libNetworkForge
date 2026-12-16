"""! @brief Render a validated inactive WireGuard server profile."""

from .vpn_provisioning import read_private_config
from .vpn_server_config import VpnServerConfig
from .wireguard_keyfile import render_wireguard
from .wireguard_server_plan import validate_wireguard_server


def render_wireguard_server(server: VpnServerConfig, content: str | None = None) -> str:
    """! @brief Render a server keyfile from one validated private source snapshot.

    @param server Validated server configuration.
    @param content Configuration text, which may contain private credentials.
    @return Rendered NetworkManager profile.
    """
    if content is None:
        content = read_private_config(server.profile.config_file)
    validate_wireguard_server(server, content)
    return render_wireguard(server.profile, content)
