"""! @brief Install and remove exclusively managed NetworkManager keyfiles."""

from pathlib import Path

from .atomic_files import AtomicPublicationError, publish_no_replace
from .keyfile_store import DEFAULT_DIRECTORY, MARKER, KeyfileStore
from .provisioning import ProvisioningError, profile_uuid, read_password, render_hotspot
from .router_config import RouterConfig
from .vpn_config import VpnProfileConfig
from .vpn_provisioning import read_private_config, vpn_profile_uuid
from .wireguard_keyfile import render_wireguard

__all__ = ["DEFAULT_DIRECTORY", "MARKER", "ProfileStore", "_publish_no_replace"]


def _publish_no_replace(source: Path, destination: Path) -> None:
    """Publish atomically without replacing an existing destination."""
    try:
        publish_no_replace(source, destination)
    except AtomicPublicationError as exc:
        raise ProvisioningError(str(exc)) from exc


class ProfileStore(KeyfileStore):
    """! @brief Render router and VPN profiles for the common keyfile store."""

    def _identifier(self, config: RouterConfig | VpnProfileConfig) -> str:
        return (
            vpn_profile_uuid(config)
            if isinstance(config, VpnProfileConfig)
            else profile_uuid(config)
        )

    def path_for(self, config: RouterConfig | VpnProfileConfig) -> Path:
        """! @brief Return the dedicated managed profile path.

        @param self ProfileStore instance.
        @param config Validated router or VPN configuration.
        @return Path to the managed hotspot keyfile.
        """
        return self.keyfile_path(self._identifier(config))

    def install(self, config: RouterConfig | VpnProfileConfig) -> Path:
        """! @brief Render and publish an inactive router profile.

        @param self ProfileStore instance.
        @param config Validated router or VPN configuration.
        @return Path to the installed or already matching keyfile.
        """
        self._check_directory()
        if isinstance(config, VpnProfileConfig):
            content = render_wireguard(config, read_private_config(config.config_file))
        else:
            content = render_hotspot(config, read_password(config.lan_wifi.password_file))
        return self.install_keyfile(self._identifier(config), content)

    def verify_vpn_content(self, config: VpnProfileConfig, content: str) -> None:
        """! @brief Verify installed keyfile against the private source snapshot.

        @param self Instance performing the operation.
        @param config Validated configuration for the operation.
        @param content Configuration text, which may contain private credentials.
        """
        if not self.verify_keyfile(self._identifier(config), render_wireguard(config, content)):
            raise ProvisioningError("Installed VPN profile differs from source configuration")

    def remove(self, config: RouterConfig | VpnProfileConfig) -> bool:
        """! @brief Remove an owned inactive profile.

        @param self ProfileStore instance.
        @param config Validated router or VPN configuration.
        @return Whether the managed hotspot keyfile was removed.
        """
        return self.remove_keyfile(self._identifier(config))
