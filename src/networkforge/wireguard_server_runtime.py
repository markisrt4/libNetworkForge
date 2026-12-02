"""! @brief NetworkManager and nftables lifecycle for a managed WireGuard server."""

import json
import socket
import subprocess
from ipaddress import ip_interface, ip_network
from pathlib import Path
from uuid import UUID

from .atomic_files import replace_private
from .firewall.backend import FirewallError
from .keyfile_store import KeyfileStore
from .nm_backend import (
    LifecycleError,
    NetworkManagerBackend,
    require_active_interface,
    require_free_interface,
)
from .vpn_if import VpnState
from .vpn_nm_settings import verify_loaded_settings
from .vpn_provisioning import read_private_config, vpn_profile_uuid
from .vpn_server_if import VpnServerIf, VpnServerStatus
from .wireguard_server_firewall import ServerFirewall
from .wireguard_server_keyfile import render_wireguard_server
from .wireguard_server_state import WireGuardServerState


class WireGuardServerRuntime(NetworkManagerBackend, VpnServerIf):
    """! @brief Manage the server's owned profile without touching VPN client resources."""

    def __init__(
        self, state: WireGuardServerState, directory: Path, profiles: KeyfileStore
    ) -> None:
        super().__init__()
        self.state = state
        self.profiles = profiles
        self.profile = state.config.profile
        self.identifier = vpn_profile_uuid(self.profile)
        self.path = profiles.keyfile_path(self.identifier)
        self.firewall = ServerFirewall(UUID(self.identifier))
        self.fingerprint_path = directory / "firewall.sha256"

    def _verify_owner(self) -> None:
        filenames = self._filenames(self.identifier)
        if filenames and (
            filenames != [str(self.path)] or self.profiles._existing(self.path) is None
        ):
            raise LifecycleError("Server profile is not owned")

    def _keyfile(self) -> str:
        return render_wireguard_server(self.state.config, self.state.source())

    def _install(self) -> None:
        self._verify_owner()
        active = self._active_devices()
        require_free_interface(
            active, self.identifier, self.profile.interface, error="Server interface is occupied"
        )
        if self.identifier in active:
            raise LifecycleError("Deactivate the server before installing its profile")
        content = self._keyfile()
        if not self.profiles.verify_keyfile(self.identifier, content):
            self.profiles.remove_keyfile(self.identifier)
        self.profiles.install_keyfile(self.identifier, content)
        self._run(["connection", "load", str(self.path)])
        self._verify_owner()
        if self._filenames(self.identifier) != [str(self.path)]:
            raise LifecycleError("Server profile failed to load")
        verify_loaded_settings(self._run, self.identifier, self.profile.interface)

    def install(self) -> None:
        """! @brief Load the inactive server under the shared profile lock."""
        with self.profiles.lifecycle_lock():
            self._install()

    def _verify_network_is_free(self) -> None:
        try:
            socket.if_nametoindex(self.profile.interface)
        except OSError:
            pass
        else:
            raise LifecycleError("A kernel interface already uses the server name")
        try:
            for address in self.state.config.addresses:
                output = subprocess.run(
                    ["ip", f"-{address.version}", "-j", "route", "show", "table", "all"],
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=10,
                ).stdout
                for route in json.loads(output):
                    destination = route.get("dst", "default")
                    if destination != "default" and address.network.overlaps(
                        ip_network(destination)
                    ):
                        raise LifecycleError("Server tunnel subnet overlaps a host route")
        except (OSError, subprocess.SubprocessError, ValueError):
            raise LifecycleError("Cannot verify server subnet availability") from None

    def _verify_forwarding(self) -> None:
        config = self.state.config
        if config.allow_lan or config.allow_internet or config.allow_peer_forwarding:
            settings = {4: "ipv4/ip_forward", 6: "ipv6/conf/all/forwarding"}
            for address in config.addresses:
                if Path("/proc/sys/net", settings[address.version]).read_text().strip() != "1":
                    raise LifecycleError("Required host IP forwarding is disabled")

    def _verify_addresses(self) -> None:
        raw = subprocess.run(
            ["ip", "-j", "address", "show", "dev", self.profile.interface],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
        try:
            addresses = {
                ip_interface(f"{item['local']}/{item['prefixlen']}")
                for device in json.loads(raw)
                for item in device["addr_info"]
                if item["scope"] != "link"
            }
        except (TypeError, KeyError, ValueError):
            raise LifecycleError("Cannot verify kernel tunnel addresses") from None
        if addresses != set(self.state.config.addresses):
            raise LifecycleError("Kernel tunnel addresses differ from persistent state")

    def _verify(self) -> None:
        self._verify_owner()
        require_active_interface(
            self._active_devices(),
            self.identifier,
            self.profile.interface,
            error="Server is not active on its assigned interface",
        )
        if read_private_config(self.fingerprint_path).strip() != self.firewall.fingerprint():
            raise LifecycleError("Server firewall policy differs from installed policy")
        config = self.state.config
        try:
            self._verify_forwarding()
            self._verify_addresses()
            observed = {}
            for setting in ("public-key", "listen-port", "allowed-ips"):
                observed[setting] = subprocess.run(
                    ["wg", "show", self.profile.interface, setting],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=True,
                ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            raise LifecycleError("Cannot verify kernel server state") from None
        expected = {
            entry.keys.public_key: {f"{ip}/{ip.max_prefixlen}" for ip in entry.peer.addresses}
            for entry in self.state.peers
            if not entry.revoked
        }
        actual = {
            fields[0]: set(fields[1:])
            for line in observed["allowed-ips"].splitlines()
            if (fields := line.replace(",", " ").split())
        }
        if (
            observed["public-key"] != self.state.keys.public_key
            or observed["listen-port"] != str(config.listen_port)
            or actual != expected
        ):
            raise LifecycleError("Kernel server settings differ from persistent state")

    def start(self) -> None:
        """! @brief Recover stale resources and install policy before activation."""
        with self.profiles.lifecycle_lock():
            self._verify_owner()
            if self.identifier in self._uuids(active=True):
                try:
                    self._verify()
                    return
                except (
                    LifecycleError,
                    FirewallError,
                    ValueError,
                    OSError,
                    subprocess.SubprocessError,
                ):
                    self.deactivate(self.identifier, error="Server remains active")
            self._verify_network_is_free()
            self._verify_forwarding()
            self._install()
            self.firewall.remove()
            fingerprint = self.firewall.install(self.state)
            replace_private(self.fingerprint_path, fingerprint + "\n")
            try:
                self.activate_verified(self.identifier, None, self._verify_activation)
            except (LifecycleError, OSError, subprocess.SubprocessError):
                if self.identifier not in self._uuids(active=True):
                    self.firewall.remove()
                    self.fingerprint_path.unlink(missing_ok=True)
                raise

    def _verify_activation(self) -> None:
        try:
            self._verify()
        except (FirewallError, ValueError) as exc:
            raise LifecycleError("Server activation verification failed") from exc

    def stop(self) -> None:
        """! @brief Deactivate the server before removing its firewall."""
        with self.profiles.lifecycle_lock():
            self._verify_owner()
            self.deactivate(self.identifier, error="Server remains active")
            self.firewall.remove()
            self.fingerprint_path.unlink(missing_ok=True)

    def remove(self) -> None:
        """! @brief Remove inactive owned runtime resources."""
        with self.profiles.lifecycle_lock():
            self._verify_owner()
            self.deactivate(self.identifier, error="Server remains active")
            self.firewall.remove()
            self.fingerprint_path.unlink(missing_ok=True)
            self.profiles.remove_keyfile(self.identifier)
            self.reload_removed_profile(self.identifier)

    def get_status(self) -> VpnServerStatus:
        """! @brief Report active service only after independent kernel verification."""
        try:
            self._verify_owner()
            if self.identifier not in self._uuids(active=True):
                return VpnServerStatus(VpnState.INACTIVE)
            self._verify()
        except (LifecycleError, FirewallError, OSError, ValueError, subprocess.SubprocessError):
            return VpnServerStatus(VpnState.FAILED)
        return VpnServerStatus(VpnState.ACTIVE, policy_verified=True)
