"""! @brief Read-only discovery for a dedicated upstream Wi-Fi adapter."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .nm_backend import LifecycleError, run_nmcli
from .radio_coordinator import dedicated
from .radio_topology import RadioPlan


@dataclass(frozen=True)
class NearbyNetwork:
    """! @brief Customer-safe wireless network observation."""

    name: str
    signal: int
    security: str


@dataclass(frozen=True)
class UpstreamAdapter:
    """! @brief Explicitly authorized upstream and protected LAN identities."""

    interface: str
    mac: str
    lan_interface: str
    lan_mac: str

    def verify(self, sysfs: Path = Path("/sys/class/net")) -> None:
        """! @brief Reject missing, changed or shared radio identities.
        @param self UpstreamAdapter instance.

        @param sysfs Linux network interface directory.
        """
        self.plan(sysfs)

    def plan(self, sysfs: Path = Path("/sys/class/net")) -> RadioPlan:
        """! @brief Revalidate pinned names before every privileged operation.
        @param self Explicit deployment assignments.
        @param sysfs Network class directory.
        @return Verified dedicated topology.
        """
        plan = dedicated(self.mac, self.lan_mac, sysfs)
        if not plan.upstream or (plan.upstream.name, plan.lan.name) != (
            self.interface,
            self.lan_interface,
        ):
            raise LifecycleError("Adapter identity changed")
        return plan


def _fields(line: str) -> list[str]:
    fields: list[str] = []
    current: list[str] = []
    escaped = False
    for character in line:
        if escaped:
            current.append(character)
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(character)
    if escaped:
        raise LifecycleError("Invalid scan response")
    fields.append("".join(current))
    return fields


def parse_scan(output: str) -> list[NearbyNetwork]:
    """! @brief Parse escaped nmcli scan rows, retaining distinct security types.

    @param output Terse escaped SSID, SIGNAL, SECURITY rows.
    @return Networks ordered by strongest signal.
    """
    networks: dict[tuple[str, str], NearbyNetwork] = {}
    for line in output.splitlines():
        fields = _fields(line)
        if len(fields) != 3:
            raise LifecycleError("Invalid scan response")
        name, signal, security = fields
        if not name or name == "--":
            continue
        if (
            len(signal) > 3
            or not signal.isascii()
            or not signal.isdecimal()
            or not 0 <= int(signal) <= 100
        ):
            raise LifecycleError("Invalid signal strength")
        if len(name.encode()) > 32 or not name.isprintable():
            continue
        network = NearbyNetwork(name, int(signal), security)
        key = (name, security)
        if key not in networks or networks[key].signal < network.signal:
            networks[key] = network
    return sorted(networks.values(), key=lambda item: (-item.signal, item.name, item.security))


def scan_upstream(
    adapter: UpstreamAdapter,
    runner: Callable[[list[str]], str] = run_nmcli,
    sysfs: Path = Path("/sys/class/net"),
) -> list[NearbyNetwork]:
    """! @brief Scan only the authorized upstream radio.

    @param adapter Authorized hardware identity.
    @param runner NetworkManager command runner.
    @param sysfs Linux network interface directory.
    @return Nearby network observations.
    """
    adapter.verify(sysfs)
    output = runner(
        [
            "--terse",
            "--escape",
            "yes",
            "--fields",
            "SSID,SIGNAL,SECURITY",
            "device",
            "wifi",
            "list",
            "ifname",
            adapter.interface,
            "--rescan",
            "yes",
        ]
    )
    adapter.verify(sysfs)
    return parse_scan(output)
