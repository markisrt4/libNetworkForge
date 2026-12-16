"""! @brief Explicit local IPv4 host discovery."""

import asyncio
from datetime import UTC, datetime
from ipaddress import IPv4Address, IPv4Network
from typing import NotRequired
from xml.etree import ElementTree

from ._types import TypedDict
from .identity import _identity, _lookup, _vendors
from .inspection import Neighbor, Snapshot, snapshot


class Device(TypedDict):
    """! @brief Live address and optional link identity."""

    is_local: NotRequired[bool]
    is_gateway: NotRequired[bool]
    locally_administered: NotRequired[bool | None]
    ip: str
    hostname: str | None
    mac: str | None
    vendor: str | None
    observed_at: str


class DiscoveryError(RuntimeError):
    """! @brief Discovery unavailable or outside supported scope."""


def parse_hosts(xml: bytes, network: IPv4Network, neighbors: list[Neighbor]) -> list[Device]:
    """! @brief Merge live IPv4 records by address.

    @param xml Local Nmap output.
    @param network Authorized range.
    @param neighbors Cache entries from the selected interface.
    @return Unique live addresses with UTC timestamps.
    """
    cache = {
        n["ip"]: n["mac"]
        for n in neighbors
        if not {"FAILED", "INCOMPLETE"}.intersection(n["state"])
    }
    seen: dict[str, Device] = {}
    now = datetime.now(UTC).isoformat()
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise DiscoveryError("Invalid Nmap XML") from exc
    if root.tag != "nmaprun":
        raise DiscoveryError("Unexpected Nmap output")
    for host in root.findall("host"):
        if host.find("status[@state='up']") is None:
            continue
        mac = host.find("address[@addrtype='mac']")
        name = host.find("hostnames/hostname")
        for element in host.findall("address[@addrtype='ipv4']"):
            ip = element.get("addr", "")
            try:
                if IPv4Address(ip) not in network:
                    continue
            except ValueError:
                continue
            device = seen.setdefault(
                ip, Device(ip=ip, mac=cache.get(ip), vendor=None, hostname=None, observed_at=now)
            )
            if mac is not None:
                if mac.get("addr") and mac.get("addr") != device["mac"]:
                    device["vendor"] = None
                device["mac"] = mac.get("addr") or device["mac"]
                device["vendor"] = mac.get("vendor") or device["vendor"]
            if name is not None:
                device["hostname"] = name.get("name") or device["hostname"]
    for record in seen.values():
        record["locally_administered"], record["vendor"] = _identity(
            record["mac"], {}, record["vendor"]
        )
    return list(seen.values())


def connected_interface(state: Snapshot, network: IPv4Network) -> str:
    """! @brief Require a single active on-link interface.

    @param state Current observations.
    @param network Candidate subnet.
    @return Verified interface name.
    """
    active = {
        link["name"]
        for link in state["interfaces"]
        if link["up"] and link["state"] == "UP" and link["kind"] in ("ether", "vlan", "bridge")
    }
    matches = {
        a["interface"]
        for a in state["addresses"]
        if a["interface"] in active and network.subnet_of(IPv4Network(a["subnet"]))
    }
    if len(matches) != 1:
        raise DiscoveryError("Require one active, directly connected Ethernet subnet")
    return matches.pop()


async def scan(
    cidr: str,
    *,
    authorized: bool = False,
    timeout: float = 30,
    max_addresses: int = 256,
    reverse_dns: bool = False,
    mdns: bool = False,
    lookup_timeout: float = 1,
    manufacturer: bool = True,
    expected_interface: str | None = None,
) -> list[Device]:
    """! @brief Discover hosts on one connected private Ethernet network.

    @param cidr Canonical RFC1918 subnet with at most 256 addresses.
    @param authorized Explicit caller attestation for this subnet.
    @param timeout Nmap runtime limit in seconds.
    @param max_addresses Per-request limit from one to 256 addresses.
    @param reverse_dns Enable PTR queries for missing names.
    @param mdns Enable optional Avahi fallback.
    @param lookup_timeout Per-query budget in seconds.
    @param manufacturer Enable offline registrant hints.
    @param expected_interface Require a particular interface if supplied.
    @return Live devices on the selected interface.
    """
    network = IPv4Network(cidr)
    if (
        authorized is not True
        or not 0 < timeout <= 120
        or type(max_addresses) is not int
        or not 1 <= max_addresses <= 256
        or network.num_addresses > max_addresses
        or not 0 < lookup_timeout <= 5
        or not any(
            network.subnet_of(IPv4Network(block))
            for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        )
    ):
        raise DiscoveryError("Check authorization, private subnet size, address limit and timeouts")
    state = await asyncio.to_thread(snapshot)
    interface = connected_interface(state, network)
    if expected_interface is not None and expected_interface != interface:
        raise DiscoveryError("Network interface changed")
    try:
        proc = await asyncio.create_subprocess_exec(
            "nmap",
            "-sn",
            "-PR",
            "-n",
            "-e",
            interface,
            "-oX",
            "-",
            str(network),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        raise DiscoveryError("Check Nmap installation and execute permission") from exc
    try:
        async with asyncio.timeout(timeout):
            xml, _ = await proc.communicate()
    except (TimeoutError, asyncio.CancelledError) as exc:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await proc.communicate()
        if isinstance(exc, TimeoutError):
            raise DiscoveryError("Discovery timed out") from exc
        raise
    if proc.returncode:
        raise DiscoveryError("Nmap failed. Check ARP privileges and interface availability.")
    refreshed = await asyncio.to_thread(snapshot)
    devices = parse_hosts(
        xml, network, [n for n in refreshed["neighbors"] if n["interface"] == interface]
    )

    local_ips = {a["ip"] for a in refreshed["addresses"] if a["interface"] == interface}
    gateways = {r["gateway"] for r in refreshed["defaults"] if r["interface"] == interface}
    own_mac = next(
        (link.get("mac") for link in refreshed["interfaces"] if link["name"] == interface), None
    )
    vendors = await asyncio.to_thread(_vendors) if manufacturer else {}
    for device in devices:
        device["is_local"] = device["ip"] in local_ips
        device["is_gateway"] = device["ip"] in gateways
        if device["is_local"] and own_mac:
            device["mac"] = own_mac
            device["vendor"] = None
        device["locally_administered"], device["vendor"] = _identity(
            device["mac"], vendors, device["vendor"] if manufacturer else None
        )

    if reverse_dns or mdns:
        limit = asyncio.Semaphore(4)

        async def resolve(item: Device) -> None:
            async with limit:
                if reverse_dns and not item["hostname"]:
                    item["hostname"] = await _lookup(item["ip"], False, lookup_timeout)
                if mdns and not item["hostname"]:
                    item["hostname"] = await _lookup(item["ip"], True, lookup_timeout)

        try:
            async with asyncio.timeout(min(timeout, 10)):
                async with asyncio.TaskGroup() as group:
                    for item in devices:
                        group.create_task(resolve(item))
        except TimeoutError:
            pass
    return devices
