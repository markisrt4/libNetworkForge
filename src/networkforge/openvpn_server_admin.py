"""! @brief OpenVPN private state, enrollment and administration operations."""

from contextlib import AbstractContextManager
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from .atomic_files import write_private_no_replace
from .lifecycle_lock import lifecycle_lock
from .openvpn_pki import create_authority, issue_certificate
from .openvpn_server_files import render_client
from .openvpn_server_runtime import firewall_for
from .openvpn_server_state import (
    SERVER_IDENTITY,
    OpenVpnEnrollment,
    OpenVpnState,
    decode_openvpn_state,
)
from .vpn_peer_allocation import allocate_peer
from .vpn_provisioning import VpnProvisioningError
from .vpn_server_config import VpnServerConfig
from .vpn_server_policy import ServerAccess
from .vpn_server_store import ServerStore


class OpenVpnAdmin:
    """! @brief Administer the persistent OpenVPN registry."""

    def __init__(self, store: ServerStore) -> None:
        """! @brief Bind administration to the private OpenVPN registry.

        @param self Instance performing the operation.
        @param store Storage used by the administrative runtime.
        """
        self.store = store

    def runtime_lock(self) -> AbstractContextManager[None]:
        """! @brief Serialize writes against the foreground server's lifetime.

        @param self Instance performing the operation.
        @return Context manager that holds the daemon lifecycle lock.
        """
        directory = self.store.directory / "runtime"
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink():
            raise VpnProvisioningError("Invalid OpenVPN runtime directory")
        return lifecycle_lock(directory)

    def load(self) -> OpenVpnState:
        """! @brief Read and validate the private registry under the state lock.

        @param self Instance performing the operation.
        @return Validated persistent server configuration and enrollments.
        """
        try:
            return decode_openvpn_state(self.store.path, self.store.read())
        except (KeyError, TypeError, ValueError):
            raise VpnProvisioningError("Cannot read installed OpenVPN state") from None

    def install(self, config: VpnServerConfig, access: ServerAccess) -> None:
        """! @brief Initialize a CA and server identity without starting a listener.

        @param self Instance performing the operation.
        @param config Validated configuration for the operation.
        @param access Explicit ingress and forwarding policy.
        """
        access.validate(config)
        if not any(address.version == 4 for address in config.addresses):
            raise ValueError("OpenVPN requires an IPv4 tunnel subnet")
        with self.store.lock(), self.runtime_lock():
            if self.store.path.exists() or self.store.path.is_symlink():
                state = self.load()
                if state.config != config or state.access != access:
                    raise VpnProvisioningError("A different OpenVPN server is already installed")
                return
            authority, tls_key = create_authority(self.store.directory)
            certificate = issue_certificate(
                self.store.directory, authority, SERVER_IDENTITY, server=True
            )
            self.store.write(OpenVpnState(config, access, authority, certificate, tls_key).encode())

    def enroll(self, name: str) -> OpenVpnEnrollment:
        """! @brief Allocate addresses and issue a fresh client certificate.

        @param self Instance performing the operation.
        @param name Persistent peer name.
        @return New peer enrollment and assigned addresses.
        """
        with self.store.lock(), self.runtime_lock():
            state = self.load()
            peer = allocate_peer(state.config, tuple(entry.peer for entry in state.peers), name)
            identity = "nf-" + uuid4().hex
            certificate = issue_certificate(
                self.store.directory, state.authority, identity, server=False
            )
            entry = OpenVpnEnrollment(peer, identity, certificate)
            self.store.write(replace(state, peers=(*state.peers, entry)).encode())
            return entry

    def change_peer(self, name: str, *, revoke: bool) -> None:
        """! @brief Withdraw authorization and erase the server's copy of the client key.

        @param self Instance performing the operation.
        @param name Persistent peer name.
        @param revoke Whether to retain the peer record with access disabled.
        """
        with self.store.lock(), self.runtime_lock():
            state = self.load()
            entry = _find(state, name)
            peers = tuple(
                replace(item, certificate=None) if item == entry else item
                for item in state.peers
                if revoke or item != entry
            )
            self.store.write(replace(state, peers=peers).encode())

    def renew_peer(self, name: str) -> OpenVpnEnrollment:
        """! @brief Replace a peer certificate while retaining its assigned addresses.

        @param self Instance performing the operation.
        @param name Persistent peer name.
        @return Updated enrollment with fresh credentials.
        """
        with self.store.lock(), self.runtime_lock():
            state = self.load()
            entry = _find(state, name)
            if entry.certificate is None:
                raise VpnProvisioningError("Revoked peers cannot be renewed")
            identity = "nf-" + uuid4().hex
            certificate = issue_certificate(
                self.store.directory, state.authority, identity, server=False
            )
            updated = replace(entry, identity=identity, certificate=certificate)
            peers = tuple(updated if item == entry else item for item in state.peers)
            self.store.write(replace(state, peers=peers).encode())
            return updated

    def renew_server(self) -> None:
        """! @brief Renew the server leaf while retaining existing client trust.

        @param self Instance performing the operation.
        """
        with self.store.lock(), self.runtime_lock():
            state = self.load()
            certificate = issue_certificate(
                self.store.directory, state.authority, SERVER_IDENTITY, server=True
            )
            self.store.write(replace(state, server=certificate).encode())

    def export(self, name: str, host: str, port: int | None, destination: Path) -> None:
        """! @brief Write an authorized enrollment to a new private profile.

        @param self Instance performing the operation.
        @param name Persistent peer name.
        @param host Public hostname or IP address for the VPN listener.
        @param port UDP port on the public endpoint.
        @param destination Path to publish the output.
        """
        with self.store.lock():
            state = self.load()
            content = render_client(
                state, _find(state, name), host, state.config.listen_port if port is None else port
            )
            write_private_no_replace(destination, content, prefix=".ovpn-client-")

    def remove(self) -> None:
        """! @brief Remove the stopped server and its private registry.

        @param self Instance performing the operation.
        """
        with self.store.lock(), self.runtime_lock():
            state = self.load()
            # A previous supervisor may have been killed without cleaning its table.
            firewall_for(state).remove()
            self.store.path.unlink()


def _find(state: OpenVpnState, name: str) -> OpenVpnEnrollment:
    for entry in state.peers:
        if entry.peer.name == name:
            return entry
    raise VpnProvisioningError("Unknown OpenVPN peer")
