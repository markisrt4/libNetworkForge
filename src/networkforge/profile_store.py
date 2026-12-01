"""Install and remove exclusively managed NetworkManager keyfiles."""

from pathlib import Path

from .atomic_files import publish_no_replace as _publish_no_replace
from .keyfile_store import DEFAULT_DIRECTORY, MARKER, KeyfileStore
from .provisioning import profile_uuid, read_password, render_hotspot
from .router_config import RouterConfig

__all__ = ["DEFAULT_DIRECTORY", "MARKER", "ProfileStore", "_publish_no_replace"]


class ProfileStore(KeyfileStore):
    """Manage inactive hotspot keyfiles in a trusted directory."""

    def path_for(self, config: RouterConfig) -> Path:
        """Return the dedicated managed profile path."""
        return self.keyfile_path(profile_uuid(config))

    def install(self, config: RouterConfig) -> Path:
        """Render and publish an inactive router profile."""
        self._check_directory()
        content = render_hotspot(config, read_password(config.lan_wifi.password_file))
        return self.install_keyfile(profile_uuid(config), content)

    def remove(self, config: RouterConfig) -> bool:
        """Remove an owned inactive profile."""
        return self.remove_keyfile(profile_uuid(config))
