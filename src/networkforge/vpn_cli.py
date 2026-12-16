"""! @brief Command interface for a dedicated protected IPv4 router."""

import argparse
import json
import subprocess
import sys
from dataclasses import replace
from ipaddress import ip_address
from pathlib import Path

from .nft_forward_guard import FirewallError, OwnedForwardGuard
from .openvpn_client_config import parse_openvpn_client
from .openvpn_client_runtime import OpenVpnTunnel, compose_openvpn_client
from .platform_capabilities import inspect_platform
from .profile_lifecycle import LifecycleError, ProfileLifecycle
from .profile_store import ProfileStore
from .provisioning import ProvisioningError
from .router_config import RouterConfig, VpnConfig
from .vpn_backend import ProtectedClientBackend
from .vpn_client_plan import plan_protected_client, plan_protected_openvpn
from .vpn_client_runtime import compose_client
from .vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from .vpn_dhcp import render_dhcp_dns
from .vpn_dhcp_runtime import DhcpRuntime
from .vpn_dhcp_store import DhcpDnsStore
from .vpn_hotspot_runtime import ManagedHotspotRuntime
from .vpn_provisioning import VpnProvisioningError, read_private_config
from .vpn_route_executor import RouteExecutionError, RouteExecutor
from .vpn_service import run_service
from .vpn_service_lock import service_lock
from .wireguard_config import parse_wireguard


def main(argv: list[str] | None = None) -> int:
    """! @brief Execute explicit VPN operations without exposing credentials.

    @param argv Command-line arguments excluding the program name.
    @return Process exit status.
    """
    parser = argparse.ArgumentParser(description="Manage a protected VPN router")
    parser.add_argument(
        "action",
        choices=(
            "validate",
            "boot-guard",
            "install",
            "start",
            "status",
            "stop",
            "resume",
            "recover",
            "supervise",
        ),
    )
    parser.add_argument("--router-config", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--protocol", choices=("wireguard", "openvpn"), default="wireguard")
    parser.add_argument("--interface")
    parser.add_argument("--openvpn-address", action="append", type=ip_address, default=[])
    parser.add_argument("--dns", action="append", required=True)
    parser.add_argument("--table", type=int, default=1000)
    parser.add_argument("--priority", type=int, default=2000)
    parser.add_argument("--dedicated-host", action="store_true")
    args = parser.parse_args(argv)
    try:
        protocol = VpnProtocol(args.protocol)
        openvpn = protocol is VpnProtocol.OPENVPN
        if openvpn and args.action not in {"validate", "install", "boot-guard", "supervise"}:
            raise VpnProvisioningError("Use systemd to operate the foreground OpenVPN client")
        addresses = tuple(args.openvpn_address)
        versions = {address.version for address in addresses}
        if openvpn:
            if (
                4 not in versions
                or len(addresses) != len(versions)
                or any(
                    address.is_unspecified
                    or address.is_multicast
                    or address.is_loopback
                    or address.is_link_local
                    for address in addresses
                )
            ):
                raise VpnProvisioningError(
                    "Specify one IPv4 and optionally one IPv6 OpenVPN address"
                )
        elif addresses:
            raise VpnProvisioningError("OpenVPN addresses require the OpenVPN protocol")
        args.interface = args.interface or ("tun-nf-client" if openvpn else "wg0")
        router = RouterConfig.load(args.router_config)
        if not router.lan_wifi.enabled or router.lan_ethernet.enabled:
            raise VpnProvisioningError("A dedicated Wi-Fi LAN is required")
        if len({args.interface, router.wan.interface, router.lan_wifi.interface}) != 3:
            raise VpnProvisioningError("VPN, WAN and LAN interfaces must differ")
        router = replace(router, vpn=VpnConfig(True, args.interface, True))
        config = VpnProfileConfig(
            args.name,
            args.interface,
            protocol,
            VpnRole.CLIENT,
            args.config.absolute(),
            dns_servers=tuple(ip_address(value) for value in args.dns),
        )
        source = read_private_config(config.config_file)
        if openvpn:
            tunnel = OpenVpnTunnel(config, parse_openvpn_client(source), addresses)
            plan = plan_protected_openvpn(
                config, router.lan_wifi.interface, args.table, args.priority, ipv6=6 in versions
            )
        else:
            plan = plan_protected_client(
                config,
                parse_wireguard(source),
                router.lan_wifi.interface,
                args.table,
                args.priority,
            )
        render_dhcp_dns(plan)
        if args.action == "validate":
            print("VPN configuration valid")
            return 0
        if not args.dedicated_host:
            raise VpnProvisioningError("Explicit dedicated-host confirmation required")
        tools: tuple[str, ...] = ("nft",) if args.action == "boot-guard" else ("nmcli",)
        if args.action not in {"boot-guard", "install"}:
            tools = ("nmcli", "ip", "nft")
        if args.action == "supervise":
            tools += ("openvpn" if openvpn else "wg",)
        if not inspect_platform(tools).router_candidate:
            raise VpnProvisioningError("VPN runtime prerequisites are unavailable")
        if args.action == "boot-guard":
            from uuid import UUID

            from .vpn_provisioning import vpn_profile_uuid

            with service_lock():
                guard = OwnedForwardGuard()
                owner = UUID(vpn_profile_uuid(config))
                try:
                    guard.verify(plan.firewall, owner)
                except FirewallError:
                    guard.install(plan.firewall, owner)
            return 0
        lifecycle = ProfileLifecycle(ProfileStore())
        if args.action == "install":
            with service_lock():
                lifecycle.install(router)
                if not openvpn:
                    lifecycle.install(config)
            return 0
        hotspot = ManagedHotspotRuntime(lifecycle, router)
        dhcp = DhcpRuntime(
            DhcpDnsStore(Path("/etc/NetworkManager/dnsmasq-shared.d"), dedicated_host=True),
            hotspot.is_active,
            hotspot.start,
            hotspot.stop,
        )
        if openvpn:
            runtime = compose_openvpn_client(lifecycle, tunnel, plan, source, dhcp)
            with service_lock():
                run_service(runtime, plan, health=tunnel.health)
            return 0
        runtime = compose_client(lifecycle, config, OwnedForwardGuard(), RouteExecutor(), dhcp)
        backend = ProtectedClientBackend(lifecycle, runtime, plan)
        if args.action == "status":
            status = backend.get_status(config)
            print(
                json.dumps(
                    {"state": status.state.value, "traffic_protected": status.traffic_protected}
                )
            )
        elif args.action == "start":
            backend.start(config)
        elif args.action == "stop":
            backend.stop(config)
        elif args.action == "supervise":
            with service_lock():
                run_service(runtime, plan)
        else:
            operations = {
                "resume": runtime.coordinator.resume,
                "recover": runtime.coordinator.recover,
            }
            with service_lock():
                operations[args.action](plan, runtime.owner)
    except (
        ValueError,
        OSError,
        LifecycleError,
        ProvisioningError,
        VpnProvisioningError,
        FirewallError,
        RouteExecutionError,
        subprocess.SubprocessError,
    ):
        print("VPN operation failed; inspect managed state before retrying", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
