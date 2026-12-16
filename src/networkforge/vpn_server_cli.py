"""! @brief Administrative command for the managed WireGuard VPN server."""

import argparse
import signal
import subprocess
from ipaddress import ip_interface, ip_network
from pathlib import Path
from threading import Event

from .firewall.backend import FirewallError
from .keyfile_store import KeyfileStore
from .lifecycle_lock import LifecycleBusy
from .nm_backend import LifecycleError
from .provisioning_error import ProvisioningError
from .vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from .vpn_if import VpnState
from .vpn_server_config import VpnServerConfig
from .vpn_server_policy import ServerAccess
from .vpn_server_store import ServerStore
from .wireguard_server_admin import WireGuardServerAdmin


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=Path("/etc/networkforge/wireguard-server"))
    actions = parser.add_subparsers(dest="action", required=True)
    install = actions.add_parser("install")
    install.add_argument("--name", default="wireguard-server")
    install.add_argument("--interface", default="wg-server")
    install.add_argument("--port", type=int, default=51820)
    install.add_argument("--address", action="append", type=ip_interface, required=True)
    install.add_argument("--ingress", required=True)
    install.add_argument("--uplink")
    install.add_argument("--lan")
    install.add_argument("--lan-network", action="append", type=ip_network, default=[])
    install.add_argument("--masquerade", action="store_true")
    install.add_argument("--allow-peer-forwarding", action="store_true")
    for name in ("start", "stop", "recover", "status", "remove", "supervise", "list"):
        actions.add_parser(name)
    for name in ("enroll", "revoke", "remove-peer", "export"):
        actions.add_parser(name).add_argument("peer")
    export = actions.choices["export"]
    export.add_argument("--endpoint", required=True)
    export.add_argument("--route", action="append", type=ip_network, required=True)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--qr", action="store_true")
    return parser


def _supervise(admin: WireGuardServerAdmin) -> None:
    stopping = Event()
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    signal.signal(signal.SIGINT, lambda *_: stopping.set())
    try:
        while not stopping.is_set():
            try:
                with admin.store.lock():
                    runtime = admin.runtime(admin.load())
                    if runtime.get_status().state is not VpnState.ACTIVE:
                        runtime.start()
            except LifecycleBusy:
                pass
            stopping.wait(5)
    finally:
        if stopping.is_set():
            with admin.store.lock():
                admin.runtime(admin.load()).stop()


def _run(args: argparse.Namespace, admin: WireGuardServerAdmin) -> int:
    match args.action:
        case "install":
            profile = VpnProfileConfig(
                args.name,
                args.interface,
                VpnProtocol.WIREGUARD,
                VpnRole.SERVER,
                admin.store.path,
            )
            config = VpnServerConfig(
                profile,
                args.port,
                tuple(args.address),
                args.lan is not None,
                args.uplink is not None,
                args.allow_peer_forwarding,
            )
            access = ServerAccess(
                args.ingress, args.uplink, args.lan, tuple(args.lan_network), args.masquerade
            )
            admin.install(config, access)
        case "enroll":
            entry = admin.enroll(args.peer)
            print(entry.peer.name, *entry.peer.addresses)
        case "revoke" | "remove-peer":
            admin.change_peer(args.peer, revoke=args.action == "revoke")
        case "export":
            admin.export(args.peer, args.endpoint, tuple(args.route), args.output, qr=args.qr)
        case "supervise":
            _supervise(admin)
        case _:
            return _lifecycle(args.action, admin)
    return 0


def _lifecycle(action: str, admin: WireGuardServerAdmin) -> int:
    with admin.store.lock():
        state = admin.load()
        runtime = admin.runtime(state)
        match action:
            case "list":
                for entry in state.peers:
                    print(
                        entry.peer.name,
                        "revoked" if entry.revoked else "enrolled",
                        entry.keys.public_key,
                        *entry.peer.addresses,
                    )
            case "start" | "recover":
                runtime.start()
            case "stop":
                runtime.stop()
            case "status":
                status = runtime.get_status()
                print(status.state.value)
                return 0 if status.policy_verified else 1
            case "remove":
                runtime.remove()
                admin.store.path.unlink()
    return 0


def main(argv: list[str] | None = None) -> int:
    """! @brief Parse and execute an administrative operation.

    @param argv Command-line arguments excluding the program name.
    @return Process exit status.
    """
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return _run(args, WireGuardServerAdmin(ServerStore(args.state), KeyfileStore()))
    except (
        FirewallError,
        LifecycleError,
        OSError,
        ProvisioningError,
        ValueError,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"VPN server operation failed: {exc}\n")
