"""! @brief Explicit local IPv4 host discovery."""

import asyncio
from datetime import UTC, datetime
from ipaddress import IPv4Address, IPv4Network
from typing import TypedDict
from xml.etree import ElementTree

from .inspection import Neighbor, snapshot


class Device(TypedDict):
    """! @brief Live address and optional link identity."""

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
                device["mac"] = mac.get("addr") or device["mac"]
                device["vendor"] = mac.get("vendor") or device["vendor"]
            if name is not None:
                device["hostname"] = name.get("name") or device["hostname"]
    return list(seen.values())


async def scan(cidr: str, *, authorized: bool = False, timeout: float = 30) -> list[Device]:
    """! @brief Discover hosts on one connected private Ethernet network.

    @param cidr Canonical RFC1918 subnet with at most 256 addresses.
    @param authorized Explicit caller attestation for this subnet.
    @param timeout Nmap runtime limit in seconds.
    @return Live devices on the selected interface.
    """
    network = IPv4Network(cidr)
    if (
        authorized is not True
        or not 0 < timeout <= 120
        or network.prefixlen < 24
        or not any(
            network.subnet_of(IPv4Network(block))
            for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        )
    ):
        raise DiscoveryError(
            "Require authorization, private /24 or smaller and timeout up to 120 seconds"
        )
    state = await asyncio.to_thread(snapshot)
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
    interface = matches.pop()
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
    return parse_hosts(
        xml, network, [n for n in refreshed["neighbors"] if n["interface"] == interface]
    )
