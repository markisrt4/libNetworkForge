"""! @brief Install and remove exclusively managed NetworkManager keyfiles."""

from pathlib import Path

from .atomic_files import publish_no_replace as _publish_no_replace
from .keyfile_store import DEFAULT_DIRECTORY, MARKER, KeyfileStore
from .provisioning import profile_uuid, read_password, render_hotspot
from .router_config import RouterConfig

__all__ = ["DEFAULT_DIRECTORY", "MARKER", "ProfileStore", "_publish_no_replace"]


class ProfileStore(KeyfileStore):
    """! @brief Manage inactive hotspot keyfiles in a trusted directory."""

    def path_for(self, config: RouterConfig) -> Path:
        """! @brief Return the dedicated managed profile path.

        @param self ProfileStore instance.
        @param config Validated router configuration.
        @return Path to the managed hotspot keyfile.
        """
        return self.keyfile_path(profile_uuid(config))

    def install(self, config: RouterConfig) -> Path:
        """! @brief Render and publish an inactive router profile.

        @param self ProfileStore instance.
        @param config Validated router configuration.
        @return Path to the installed or already matching keyfile.
        """
        self._check_directory()
        content = render_hotspot(config, read_password(config.lan_wifi.password_file))
        return self.install_keyfile(profile_uuid(config), content)

    def remove(self, config: RouterConfig) -> bool:
        """! @brief Remove an owned inactive profile.

        @param self ProfileStore instance.
        @param config Validated router configuration.
        @return Whether the managed hotspot keyfile was removed.
        """
        return self.remove_keyfile(profile_uuid(config))
