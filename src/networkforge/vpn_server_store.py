"""! @brief Private, versioned storage for managed VPN server state."""

import json
import os
import stat
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from .atomic_files import replace_private
from .lifecycle_lock import lifecycle_lock
from .vpn_provisioning import VpnProvisioningError, read_private_config


class ServerStore:
    """! @brief Serialize all administration of a server under a private directory."""

    def __init__(self, directory: Path) -> None:
        """! @brief Bind the server registry to its private directory.

        @param self Instance performing the operation.
        @param directory Directory used for private state or runtime resources.
        """
        self.directory = directory
        self.path = directory / "state.json"

    def lock(self) -> AbstractContextManager[None]:
        """! @brief Require a private directory before acquiring its lifecycle lock.

        @param self Instance performing the operation.
        @return Context manager that holds the registry lock.
        """
        if not self.directory.is_absolute():
            raise ValueError("Server state directory must be absolute")
        for parent in reversed(self.directory.parents):
            _require_trusted_parent(parent)
        self.directory.mkdir(mode=0o700, exist_ok=True)
        info = self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise VpnProvisioningError("Server state directory must be privately owned")
        return lifecycle_lock(self.directory)

    def read(self) -> dict[str, Any]:
        """! @brief Read the current state from a single private snapshot.

        @param self Instance performing the operation.
        @return Current persistent registry fields.
        """
        try:
            document = json.loads(read_private_config(self.path))
            if not isinstance(document, dict) or document.get("version") != 1:
                raise ValueError
        except ValueError:
            raise VpnProvisioningError("Cannot read installed server state") from None
        return document

    def write(self, document: dict[str, Any]) -> None:
        """! @brief Durably publish versioned state while holding the lifecycle lock.

        @param self Instance performing the operation.
        @param document State fields to persist.
        """
        content = json.dumps({"version": 1, **document}, indent=2) + "\n"
        if len(content.encode("utf-8")) > 256 * 1024:
            raise VpnProvisioningError("VPN server state capacity exceeded")
        replace_private(self.path, content)


def _require_trusted_parent(parent: Path) -> None:
    info = parent.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid not in {0, os.geteuid()}
        or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)
    ):
        raise VpnProvisioningError("Untrusted VPN server state parent directory")
