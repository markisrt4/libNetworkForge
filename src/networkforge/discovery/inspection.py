"""! @brief Read-only Linux IPv4 observations."""

import json
import os
import socket
import subprocess
from datetime import UTC, datetime
from ipaddress import IPv4Address, IPv4Interface, ip_address
from pathlib import Path
from typing import Any, NotRequired

from ..interface_probe import InterfaceProbe
from ..platform.capabilities import inspect_platform
from ._types import TypedDict


class Link(TypedDict):
    """! @brief Operational and administrative link state."""

    mac: NotRequired[str | None]
    name: str
    state: str
    up: bool
    virtual: bool | None
    kind: str


class Address(TypedDict):
    """! @brief IPv4 assignment with canonical network."""

    interface: str
    ip: str
    prefix: int
    subnet: str


class Route(TypedDict):
    """! @brief One kernel next hop."""

    destination: str
    table: str
    interface: str
    gateway: str | None
    source: str | None
    metric: int
    kind: str


class Rule(TypedDict):
    """! @brief Policy lookup and selectors."""

    priority: int
    table: str | None
    selectors: dict[str, object]


class Neighbor(TypedDict):
    """! @brief Kernel neighbor cache entry."""

    interface: str
    ip: str
    mac: str | None
    state: list[str]


class Snapshot(TypedDict):
    """! @brief Independent observations and unavailable data sources."""

    observed_at: NotRequired[str]
    lan: NotRequired[str | None]
    vpn: NotRequired[str | None]
    upstream_dns: NotRequired[list[str]]
    interfaces: list[Link]
    addresses: list[Address]
    routes: list[Route]
    rules: list[Rule]
    defaults: list[Route]
    gateways: list[str]
    preferred: str | None
    neighbors: list[Neighbor]
    dns: list[str]
    missing_tools: list[str]
    warnings: list[str]


def preferred_ipv4(destination: str = "192.0.2.1") -> str | None:
    """! @brief Ask the kernel to select a source without sending a datagram.

    @param destination Numeric IPv4 route selection target.
    @return Selected local address or None if unavailable.
    """
    target = str(IPv4Address(destination))
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((target, 9))
            source = IPv4Address(sock.getsockname()[0])
            if not source.is_unspecified and not source.is_loopback:
                return str(source)
    except OSError:
        pass
    return None


def _read(args: str, warnings: list[str]) -> list[dict[str, Any]]:
    try:
        data = json.loads(
            subprocess.check_output(
                ["ip", "-j", *args.split()], timeout=2, stderr=subprocess.DEVNULL
            )
        )
        if isinstance(data, list) and all(isinstance(row, dict) for row in data):
            return data
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    warnings.append(f"Cannot read ip {args}. Check iproute2 support and permissions.")
    return []


_RESOLVED = Path("/run/systemd/resolve/resolv.conf")


def _dns(warnings: list[str], *, upstream: bool = False) -> list[str]:
    paths = [Path("/etc/resolv.conf")]
    if prefix := os.getenv("PREFIX"):
        paths.insert(0, Path(prefix) / "etc/resolv.conf")
    for path in [_RESOLVED] if upstream else paths:
        try:
            lines = path.read_text(errors="replace").splitlines()
        except OSError:
            continue
        servers: list[str] = []
        for line in lines:
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "nameserver":
                try:
                    servers.append(str(ip_address(parts[1])))
                except ValueError:
                    warnings.append("Invalid nameserver address.")
        if servers:
            return list(dict.fromkeys(servers))
    if upstream:
        return []
    warnings.append("No visible resolv.conf nameservers. Check system resolver settings.")
    return []


def is_vpn(link: Link) -> bool:
    """! @brief Identify tunnel-like links using kernel type and common names.

    @param link Observed interface.
    @return Whether the link appears to be a tunnel.
    """
    kind = link["kind"]
    return kind in {"tun", "wireguard", "xfrm", "vti", "ipip", "gre", "tap", "ppp"} or (
        kind in {"none", "unknown", "ether"}
        and link["name"].startswith(("tun", "wg", "tailscale", "ppp", "tap"))
    )


def _select(
    links: list[Link],
    addresses: list[Address],
    defaults: list[Route],
    preferred: str | None,
    *,
    vpn: bool,
) -> str | None:
    eligible = set()
    for link in links:
        kind = link["kind"]
        tunnel = is_vpn(link)
        if not link["up"] or link["state"] not in ("UP", "UNKNOWN"):
            continue
        if tunnel == vpn and (
            vpn or kind in {"ether", "bridge", "vlan", "bond", "wifi", "wlan", "wireless"}
        ):
            eligible.add(link["name"])
    ranked = []
    for a in addresses:
        name = a["interface"]
        ip = IPv4Address(a["ip"])
        if name not in eligible or ip.is_loopback or ip.is_unspecified or ip.is_multicast:
            continue
        metric = min((r["metric"] for r in defaults if r["interface"] == name), default=2**32)
        ranked.append((str(ip) != preferred, ip.is_link_local, metric, name, int(ip), str(ip)))
    return min(ranked)[-1] if ranked else None


def snapshot() -> Snapshot:
    """! @brief Inspect all links and IPv4 tables without external probes.

    @return JSON-ready snapshot including partial failures.
    """
    warnings: list[str] = []
    links: list[Link] = []
    addresses: list[Address] = []
    for row in _read("-d address show", warnings):
        name = str(row.get("ifname", ""))
        if not name or "/" in name or name in (".", ".."):
            continue
        path = InterfaceProbe.SYS_CLASS_NET / name
        try:
            virtual: bool | None = "virtual" in path.resolve(strict=True).parts
        except (OSError, RuntimeError):
            virtual = None
        links.append(
            Link(
                name=name,
                mac=row.get("address"),
                state=row.get("operstate", "UNKNOWN"),
                up="UP" in row.get("flags", []),
                virtual=virtual,
                kind=row.get("linkinfo", {}).get("info_kind", row.get("link_type", "unknown")),
            )
        )
        for item in row.get("addr_info", []):
            if item.get("family") == "inet":
                try:
                    addr = IPv4Interface(f"{item['local']}/{item['prefixlen']}")
                except (ValueError, KeyError):
                    warnings.append("Invalid IPv4 assignment.")
                    continue
                addresses.append(
                    Address(
                        interface=name,
                        ip=str(addr.ip),
                        prefix=addr.network.prefixlen,
                        subnet=str(addr.network),
                    )
                )
    routes: list[Route] = []
    for row in _read("-4 route show table all", warnings):
        for hop in row.get("nexthops") or [row]:
            routes.append(
                Route(
                    destination=row.get("dst", "default"),
                    table=str(row.get("table", "main")),
                    interface=hop.get("dev", ""),
                    gateway=hop.get("gateway"),
                    source=row.get("prefsrc"),
                    metric=row.get("metric", 0),
                    kind=row.get("type", "unicast"),
                )
            )
    defaults = [
        r for r in routes if r["destination"] in ("default", "0.0.0.0/0") and r["kind"] == "unicast"
    ]
    rules = [
        Rule(
            priority=r.get("priority", 0),
            table=str(r["table"]) if "table" in r else None,
            selectors=r,
        )
        for r in _read("-4 rule show", warnings)
    ]
    neighbors = [
        Neighbor(interface=n["dev"], ip=n["dst"], mac=n.get("lladdr"), state=n.get("state", []))
        for n in _read("-4 neigh show", warnings)
        if "dev" in n and "dst" in n
    ]
    preferred = preferred_ipv4()
    return Snapshot(
        observed_at=datetime.now(UTC).isoformat(),
        lan=_select(links, addresses, defaults, preferred, vpn=False),
        vpn=_select(links, addresses, defaults, preferred, vpn=True),
        upstream_dns=[s for s in _dns(warnings, upstream=True) if not ip_address(s).is_loopback],
        interfaces=links,
        addresses=addresses,
        routes=routes,
        rules=rules,
        defaults=defaults,
        gateways=list(dict.fromkeys(g for r in defaults if (g := r["gateway"]))),
        preferred=preferred,
        neighbors=neighbors,
        dns=_dns(warnings),
        missing_tools=list(inspect_platform(("ip", "ping", "dig", "nmap")).missing_tools),
        warnings=warnings,
    )
