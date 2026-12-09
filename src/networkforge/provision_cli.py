"""! @brief Explicit router provisioning and activation commands."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from .profile_lifecycle import LifecycleError, ProfileLifecycle
from .profile_store import ProfileStore
from .provisioning import ProvisioningError
from .router_config import RouterConfig, RouterConfigError
from .router_manager import RouterManager, RouterManagerError


def main(argv: list[str] | None = None) -> int:
    """! @brief Validate, install or remove a managed router profile.

    @param argv CLI arguments excluding the executable, or None to use the process arguments.
    @return Exit status for the requested command.
    """
    parser = argparse.ArgumentParser(
        description=__doc__.removeprefix("! @brief ") if __doc__ else None
    )
    parser.add_argument("action", choices=("validate", "install", "remove", "start", "stop"))
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        config = RouterConfig.load(args.config)
        if args.action in {"validate", "install", "start"}:
            RouterManager(config).validate()
        if args.action == "validate":
            print("Configured interfaces and password file validated")
            return 0
        if os.geteuid() != 0:
            raise ProvisioningError("Profile changes require root privileges")
        lifecycle = ProfileLifecycle(ProfileStore())
        if args.action == "install":
            lifecycle.install(config)
            print("Profile installed; activation is not automatic")
        elif args.action == "start":
            lifecycle.start(config)
            print("Managed connection active")
        elif args.action == "stop":
            lifecycle.stop(config)
            print("Managed connection inactive")
        else:
            removed = lifecycle.remove(config)
            print("Profile removed" if removed else "No managed profile found")
        return 0
    except (
        RouterConfigError,
        RouterManagerError,
        ProvisioningError,
        LifecycleError,
        OSError,
        subprocess.SubprocessError,
    ) as error:
        # Avoid printing command output or keyfile contents.
        print(f"Provisioning failed ({type(error).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
