"""! @brief Owned OpenVPN client process for protected LAN forwarding."""

import json
import socket
import subprocess
import time
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv6Address, ip_address
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from .atomic_files import write_private_no_replace
from .nft_forward_guard import OwnedForwardGuard
from .openvpn_client_config import OpenVpnClientConfig
from .profile_lifecycle import LifecycleError, ProfileLifecycle
from .vpn_client_lifecycle import ClientLifecycle
from .vpn_client_plan import ClientPlan
from .vpn_client_runtime import ClientRuntime
from .vpn_config import VpnProfileConfig
from .vpn_dhcp_runtime import DhcpRuntime
from .vpn_health import HandshakeHealth
from .vpn_provisioning import VpnProvisioningError, read_private_config, vpn_profile_uuid
from .vpn_route_executor import RouteExecutor


@dataclass(slots=True)
class OpenVpnTunnel:
    """! @brief Launch one private foreground tunnel inside the protected supervisor."""

    config: VpnProfileConfig
    profile: OpenVpnClientConfig = field(repr=False)
    addresses: tuple[IPv4Address | IPv6Address, ...]
    _process: subprocess.Popen[bytes] | None = field(default=None, init=False, repr=False)
    _ifindex: int | None = field(default=None, init=False)

    def start(self) -> None:
        """! @brief Wait for authenticated initialization before enabling LAN routes.

        @param self Instance performing the operation.
        """
        if self._process is not None:
            raise LifecycleError("OpenVPN process is already owned")
        try:
            socket.if_nametoindex(self.config.interface)
        except OSError:
            pass
        else:
            raise LifecycleError("OpenVPN interface is occupied")
        with TemporaryDirectory(prefix="nf-ovpn-", dir="/run") as temporary:
            directory = Path(temporary)
            path = directory / "client.conf"
            content = self.profile.render(
                self.config.interface, ipv6=any(address.version == 6 for address in self.addresses)
            )
            write_private_no_replace(path, content, prefix=".client-")
            management = directory / "state.sock"
            # A relative socket address keeps OpenVPN's bind path below Linux's limit.
            process = subprocess.Popen(
                ["openvpn", "--config", str(path), "--management", "state.sock", "unix"],
                cwd=directory,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                umask=0o077,
            )
            self._process = process
            try:
                self._wait_for_tls(process, management)
                self._ifindex = socket.if_nametoindex(self.config.interface)
                self._configure_addresses()
                self.verify()
            except (LifecycleError, OSError, subprocess.SubprocessError):
                self.stop()
                raise

    @staticmethod
    def _wait_for_tls(process: subprocess.Popen[bytes], management: Path) -> None:
        deadline = time.monotonic() + 30
        while process.poll() is None and time.monotonic() < deadline:
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as channel:
                    channel.settimeout(0.5)
                    channel.connect(str(management))
                    channel.sendall(b"state\n")
                    with channel.makefile("rb") as stream:
                        for line in stream:
                            if line.rstrip() == b"END":
                                break
                            fields = line.split(b",")
                            if (
                                len(fields) > 3
                                and fields[0].isdigit()
                                and fields[1:3] == [b"CONNECTED", b"SUCCESS"]
                            ):
                                return
                            if time.monotonic() >= deadline:
                                break
            except OSError:
                pass
            time.sleep(0.2)
        raise LifecycleError("OpenVPN failed to initialize an authenticated tunnel")

    def _configure_addresses(self) -> None:
        commands = [
            ["ip", "link", "set", "dev", self.config.interface, "up"],
            *(
                [
                    "ip",
                    "address",
                    "add",
                    f"{address}/{address.max_prefixlen}",
                    "dev",
                    self.config.interface,
                    "noprefixroute",
                ]
                for address in self.addresses
            ),
        ]
        for command in commands:
            subprocess.run(command, check=True, capture_output=True, timeout=5)

    def is_active(self) -> bool:
        """! @brief Inspect the owned process and original kernel interface identity.

        @param self Instance performing the operation.
        @return Whether the owned tunnel is active.
        """
        if self._process is None or self._process.poll() is not None or self._ifindex is None:
            return False
        try:
            return socket.if_nametoindex(self.config.interface) == self._ifindex
        except OSError:
            return False

    def verify(self) -> None:
        """! @brief Confirm TLS initialization and requested tunnel address families.

        @param self Instance performing the operation.
        """
        if not self.is_active():
            raise LifecycleError("OpenVPN client is inactive")
        result = subprocess.run(
            ["ip", "-j", "address", "show", "dev", self.config.interface],
            check=True,
            capture_output=True,
            timeout=5,
        )
        try:
            observed = {
                ip_address(item["local"])
                for device in json.loads(result.stdout)
                for item in device["addr_info"]
                if item["scope"] == "global"
            }
        except (ValueError, TypeError, KeyError):
            raise LifecycleError("Cannot verify OpenVPN tunnel addresses") from None
        if observed != set(self.addresses):
            raise LifecycleError("OpenVPN tunnel addresses do not match configured families")

    def health(self) -> HandshakeHealth:
        """! @brief Combine OpenVPN keepalive liveness and observed interface health.

        @param self Instance performing the operation.
        @return Observed tunnel health.
        """
        try:
            self.verify()
        except (LifecycleError, OSError, subprocess.SubprocessError):
            return HandshakeHealth(None, False)
        return HandshakeHealth(None, True)

    def stop(self) -> None:
        """! @brief Stop only the supervisor-owned OpenVPN child.

        @param self Instance performing the operation.
        """
        process = self._process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        self._process = None
        self._ifindex = None


def compose_openvpn_client(
    lifecycle: ProfileLifecycle,
    tunnel: OpenVpnTunnel,
    plan: ClientPlan,
    source: str,
    dhcp: DhcpRuntime,
) -> ClientRuntime:
    """! @brief Use the same protected coordinator and profile lock as WireGuard.

    @param lifecycle NetworkManager profile lifecycle coordinator.
    @param tunnel Bound or parsed tunnel configuration.
    @param plan Verified tunnel protection and routing plan.
    @param source Private configuration snapshot bound to the runtime.
    @param dhcp Managed DHCP and DNS runtime.
    @return OpenVPN client bound to the protection coordinator.
    """

    def verify_plan(candidate: ClientPlan) -> None:
        if candidate != plan or read_private_config(tunnel.config.config_file) != source:
            raise VpnProvisioningError("OpenVPN client source or route plan changed")

    coordinator = ClientLifecycle(
        OwnedForwardGuard(),
        RouteExecutor(),
        lifecycle.store.lifecycle_lock,
        tunnel.start,
        tunnel.stop,
        tunnel.verify,
        verify_plan,
        dhcp,
    )
    return ClientRuntime(coordinator, tunnel, UUID(vpn_profile_uuid(tunnel.config)))
