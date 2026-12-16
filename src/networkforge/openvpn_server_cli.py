"""! @brief Administrative command for the OpenVPN server."""

import argparse
import subprocess
from contextlib import ExitStack
from ipaddress import ip_interface, ip_network
from pathlib import Path

from .firewall.backend import FirewallError
from .lifecycle_lock import LifecycleBusy
from .nm_backend import LifecycleError
from .openvpn_server_admin import OpenVpnAdmin
from .openvpn_server_runtime import serve, unit_command
from .provisioning_error import ProvisioningError
from .vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from .vpn_server_config import VpnServerConfig
from .vpn_server_policy import ServerAccess
from .vpn_server_store import ServerStore

_STATE = Path("/etc/networkforge/openvpn-server")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    install = actions.add_parser("install")
    install.add_argument("--name", default="openvpn-server")
    install.add_argument("--interface", default="tun-nf")
    install.add_argument("--port", type=int, default=1194)
    install.add_argument("--address", action="append", type=ip_interface, required=True)
    install.add_argument("--ingress", required=True)
    install.add_argument("--uplink")
    install.add_argument("--lan")
    install.add_argument("--lan-network", action="append", type=ip_network, default=[])
    install.add_argument("--masquerade", action="store_true")
    install.add_argument("--allow-peer-forwarding", action="store_true")
    for name in ("start", "stop", "status", "recover", "remove", "serve", "list", "renew-server"):
        actions.add_parser(name)
    for name in ("enroll", "revoke", "remove-peer", "renew-peer", "export"):
        actions.add_parser(name).add_argument("peer")
    export = actions.choices["export"]
    export.add_argument("--host", required=True)
    export.add_argument("--port", type=int)
    export.add_argument("--output", type=Path, required=True)
    return parser


def _run(args: argparse.Namespace, admin: OpenVpnAdmin) -> int:
    match args.action:
        case "install":
            profile = VpnProfileConfig(
                args.name, args.interface, VpnProtocol.OPENVPN, VpnRole.SERVER, admin.store.path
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
        case "list":
            with admin.store.lock():
                for entry in admin.load().peers:
                    print(
                        entry.peer.name,
                        "enrolled" if entry.certificate else "revoked",
                        *entry.peer.addresses,
                    )
        case "revoke" | "remove-peer":
            admin.change_peer(args.peer, revoke=args.action == "revoke")
        case "renew-peer":
            admin.renew_peer(args.peer)
        case "renew-server":
            admin.renew_server()
        case "export":
            admin.export(args.peer, args.host, args.port, args.output)
        case "remove":
            admin.remove()
        case "start" | "stop" | "status":
            return unit_command(args.action)
        case "recover":
            return unit_command("restart")
        case "serve":
            with ExitStack() as runtime:
                with admin.store.lock():
                    runtime.enter_context(admin.runtime_lock())
                    state = admin.load()
                serve(state)
    return 0


def main(argv: list[str] | None = None) -> int:
    """! @brief Parse and execute a managed OpenVPN operation.

    @param argv Command-line arguments excluding the program name.
    @return Process exit status.
    """
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return _run(args, OpenVpnAdmin(ServerStore(_STATE)))
    except LifecycleBusy:
        parser.exit(1, "OpenVPN operation busy. Stop the service before changing server state.\n")
    except (
        FirewallError,
        LifecycleError,
        OSError,
        ProvisioningError,
        ValueError,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"OpenVPN server operation failed: {exc}\n")
