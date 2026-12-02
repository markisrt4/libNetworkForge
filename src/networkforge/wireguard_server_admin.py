"""! @brief WireGuard server and peer administration under a single state lock."""

import subprocess
from dataclasses import replace
from ipaddress import IPv4Network, IPv6Network
from pathlib import Path

from .atomic_files import write_private_no_replace
from .keyfile_store import KeyfileStore
from .vpn_if import VpnState
from .vpn_peer_allocation import allocate_peer
from .vpn_provisioning import VpnProvisioningError
from .vpn_server_config import VpnServerConfig
from .vpn_server_policy import ServerAccess
from .vpn_server_store import ServerStore
from .wireguard_keys import WireGuardKeyPair, generate_key_pair, generate_preshared_key
from .wireguard_peer_export import export_client_profile, render_client_profile
from .wireguard_server_runtime import WireGuardServerRuntime
from .wireguard_server_state import Enrollment, WireGuardServerState, decode_state


class WireGuardServerAdmin:
    """! @brief Coordinate persistent state with owned kernel and NetworkManager resources."""

    def __init__(self, store: ServerStore, profiles: KeyfileStore) -> None:
        self.store = store
        self.profiles = profiles

    def load(self) -> WireGuardServerState:
        """! @brief Load current desired state while the caller holds the state lock."""
        try:
            return decode_state(self.store.path, self.store.read())
        except (ValueError, KeyError, TypeError):
            raise VpnProvisioningError("Invalid WireGuard server state") from None

    def runtime(self, state: WireGuardServerState) -> WireGuardServerRuntime:
        """! @brief Bind a runtime to the current state snapshot."""
        return WireGuardServerRuntime(state, self.store.directory, self.profiles)

    def install(self, config: VpnServerConfig, access: ServerAccess) -> None:
        """! @brief Save the initial private state and provision an inactive connection."""
        access.validate(config)
        with self.store.lock():
            if self.store.path.exists() or self.store.path.is_symlink():
                state = self.load()
                if state.config != config or state.access != access:
                    raise VpnProvisioningError("A different server is already installed")
            else:
                state = WireGuardServerState(config, access, generate_key_pair())
                self.store.write(state.encode())
            self.runtime(state).install()

    def _commit(self, previous: WireGuardServerState, updated: WireGuardServerState) -> None:
        runtime = self.runtime(previous)
        status = runtime.get_status()
        # Even a failed status can represent a live kernel peer. Confirm teardown first.
        runtime.stop()
        self.store.write(updated.encode())
        runtime = self.runtime(updated)
        if status.state in (VpnState.ACTIVE, VpnState.FAILED):
            runtime.start()
        else:
            runtime.install()

    def enroll(self, name: str) -> Enrollment:
        """! @brief Allocate both address families and issue a new enrollment."""
        with self.store.lock():
            state = self.load()
            peer = allocate_peer(state.config, tuple(entry.peer for entry in state.peers), name)
            entry = Enrollment(peer, generate_key_pair(), generate_preshared_key())
            self._commit(state, replace(state, peers=(*state.peers, entry)))
            return entry

    def change_peer(self, name: str, *, revoke: bool) -> None:
        """! @brief Revoke a credential or delete its record and release its allocation."""
        with self.store.lock():
            state = self.load()
            entry = _find(state, name)
            if revoke and entry.revoked:
                return
            tombstone = replace(
                entry, keys=WireGuardKeyPair("", entry.keys.public_key), preshared="", revoked=True
            )
            peers = tuple(
                tombstone if item == entry else item
                for item in state.peers
                if revoke or item != entry
            )
            self._commit(state, replace(state, peers=peers))

    def export(
        self,
        name: str,
        endpoint: str,
        routes: tuple[IPv4Network | IPv6Network, ...],
        destination: Path,
        *,
        qr: bool,
    ) -> None:
        """! @brief Publish a client profile or SVG QR code as a private file."""
        with self.store.lock():
            state = self.load()
            entry = _find(state, name)
            if entry.revoked:
                raise VpnProvisioningError("Revoked peers cannot be exported")
            content = render_client_profile(
                state.config,
                entry.peer,
                entry.keys,
                state.keys.public_key,
                endpoint,
                routes,
                entry.preshared,
            )
            if qr:
                try:
                    svg = subprocess.run(
                        ["qrencode", "-t", "SVG", "-o", "-"],
                        input=content,
                        capture_output=True,
                        text=True,
                        check=True,
                        timeout=10,
                    ).stdout
                except (OSError, subprocess.SubprocessError):
                    raise VpnProvisioningError("QR encoding failed") from None
                write_private_no_replace(destination, svg, prefix=".wg-qr-")
            else:
                export_client_profile(destination, content)


def _find(state: WireGuardServerState, name: str) -> Enrollment:
    for entry in state.peers:
        if entry.peer.name == name:
            return entry
    raise VpnProvisioningError("Unknown VPN peer")
