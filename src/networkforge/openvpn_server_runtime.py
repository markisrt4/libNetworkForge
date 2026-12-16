"""! @brief Run a managed OpenVPN foreground process behind owned firewall policy."""

import os
import signal
import socket
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from uuid import UUID

from .nm_backend import LifecycleError
from .openvpn_server_files import write_runtime_files
from .openvpn_server_state import OpenVpnState
from .vpn_provisioning import vpn_profile_uuid
from .vpn_server_firewall import ServerFirewall, render_udp_server_firewall
from .vpn_server_network import verify_free_server_network, verify_server_forwarding

UNIT = "networkforge-openvpn-server.service"
RUNTIME = Path("/run/networkforge-openvpn-server")


def firewall_for(state: OpenVpnState) -> ServerFirewall:
    """! @brief Resolve the protocol-specific firewall owner.

    @param state Current persistent server state.
    @return Firewall table manager bound to the server identity.
    """
    return ServerFirewall(UUID(vpn_profile_uuid(state.config.profile)))


def unit_command(operation: str) -> int:
    """! @brief Operate the managed systemd service via its existing unit.

    @param operation Requested systemd operation.
    @return Exit status from systemctl.
    """
    return subprocess.run(["systemctl", operation, UNIT], check=False, timeout=120).returncode


def _ready() -> None:
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
            channel.sendto(b"READY=1", "\0" + address[1:] if address.startswith("@") else address)


def _monitor(
    process: subprocess.Popen[bytes],
    state: OpenVpnState,
    firewall: ServerFirewall,
    fingerprint: str,
    stopping: Event,
) -> None:
    interface = Path("/sys/class/net", state.config.profile.interface)
    while not stopping.wait(0.25):
        if process.poll() is not None:
            raise LifecycleError("OpenVPN exited before its tunnel became ready")
        if interface.exists():
            _ready()
            break
    while not stopping.wait(1):
        if process.poll() is not None:
            raise LifecycleError("OpenVPN exited unexpectedly")
        if not interface.exists() or firewall.fingerprint() != fingerprint:
            raise LifecycleError("OpenVPN tunnel or firewall policy changed")
        verify_server_forwarding(state.config)


def _stop_process(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


def serve(state: OpenVpnState) -> None:
    """! @brief Guard and supervise OpenVPN while the caller holds the runtime lock.

    @param state Current persistent server state.
    """
    stopping = Event()
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    signal.signal(signal.SIGINT, lambda *_: stopping.set())
    verify_free_server_network(state.config)
    verify_server_forwarding(state.config)
    firewall = firewall_for(state)
    with TemporaryDirectory(prefix="instance-", dir=RUNTIME) as temporary:
        directory = Path(temporary)
        write_runtime_files(directory, state)
        firewall.remove()
        rules = render_udp_server_firewall(
            firewall.table, state.config, state.access, ipv4_listener=True
        )
        fingerprint = firewall.install_rules(rules)
        try:
            process = subprocess.Popen(
                ["openvpn", "--config", "server.conf"],
                cwd=directory,
                stdin=subprocess.DEVNULL,
                umask=0o077,
            )
        except OSError:
            firewall.remove()
            raise
        try:
            _monitor(process, state, firewall, fingerprint, stopping)
        finally:
            _stop_process(process)
            firewall.remove()
