"""! @brief Independent bounded reachability and DNS tests."""

import re
import subprocess
import time
from contextvars import ContextVar
from enum import StrEnum
from ipaddress import IPv4Address, ip_address
from threading import Event
from typing import NotRequired

from ._types import TypedDict
from .inspection import Snapshot


class Outcome(StrEnum):
    """! @brief Result of a single command."""

    SUCCESS = "success"
    TIMEOUT = "timeout"
    NXDOMAIN = "nxdomain"
    SERVFAIL = "servfail"
    NO_IPV4 = "no_ipv4"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


class Connectivity(StrEnum):
    """! @brief Highest demonstrated connectivity."""

    UNTESTED = "untested"
    OFFLINE = "offline"
    LOCAL = "local"
    INTERNET = "internet"


class Health(StrEnum):
    """! @brief Reliability of tested paths."""

    UNTESTED = "untested"
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    OFFLINE = "offline"


class Attempt(TypedDict):
    """! @brief One response and separate process and protocol times."""

    outcome: Outcome
    elapsed_ms: float
    protocol_ms: float | None
    answers: list[str]
    detail: str


class Probe(TypedDict):
    """! @brief One timed probe with advice."""

    attempts: NotRequired[list[Attempt]]
    intermittent: NotRequired[bool]
    protocol_ms: NotRequired[float | None]
    target: str
    ok: bool
    latency_ms: float
    answers: list[str]
    detail: str


class Report(TypedDict):
    """! @brief Independent connectivity observations."""

    connectivity: NotRequired[Connectivity]
    health: NotRequired[Health]
    gateways: list[Probe]
    internet: Probe | None
    hostname: str
    resolvers: list[Probe]
    advice: list[str]


_stop: ContextVar[Event | None] = ContextVar("stop", default=None)


def _attempt(target: str, timeout: float, hostname: str) -> Attempt:
    if (stop := _stop.get()) and stop.is_set():
        raise InterruptedError
    start = time.monotonic()
    answers: list[str] = []
    protocol = None
    outcome = Outcome.FAILED
    if hostname:
        command = [
            "dig",
            "-r",
            "@" + str(ip_address(target)),
            "-q",
            hostname,
            "-t",
            "A",
            "+tries=1",
            "+noall",
            "+comments",
            "+answer",
            "+stats",
        ]
        detail = "DNS request failed. Check the resolver path and access policy."
    else:
        command = ["ping", "-n", "-c", "1", str(IPv4Address(target))]
        detail = "No echo reply. Check routes, permissions and ICMP filtering."
    try:
        result = subprocess.run(
            command, check=False, capture_output=True, text=True, timeout=timeout, errors="replace"
        )
        output = result.stdout or ""
        match = re.search(
            r"Query time:\s*([0-9]+) msec" if hostname else r"time=([0-9]+(?:[.,][0-9]+)?)\s*ms",
            output,
        )
        if match:
            protocol = float(match[1].replace(",", "."))
        if hostname:
            status = re.search(r"status: ([A-Z0-9]+)", output)
            code = status[1] if status else ""
            if code == "NXDOMAIN":
                outcome, detail = Outcome.NXDOMAIN, "Name does not exist. Verify the hostname."
            elif code == "SERVFAIL":
                outcome, detail = (
                    Outcome.SERVFAIL,
                    "Resolver failure. Check upstream service and DNSSEC.",
                )
            elif not result.returncode and code in ("", "NOERROR"):
                for line in output.splitlines():
                    fields = line.split()
                    if len(fields) == 1 or (len(fields) >= 5 and fields[-3:-1] == ["IN", "A"]):
                        try:
                            answers.append(str(IPv4Address(fields[-1])))
                        except ValueError:
                            continue
                if answers:
                    outcome, detail = Outcome.SUCCESS, "IPv4 answer received."
                elif code == "NOERROR":
                    outcome, detail = (
                        Outcome.NO_IPV4,
                        "Successful response without an A record. Check address family.",
                    )
            elif "timed out" in (output + str(result.stderr)).lower():
                outcome, detail = Outcome.TIMEOUT, "DNS timeout. Check resolver reachability."
        elif not result.returncode:
            outcome, detail = Outcome.SUCCESS, "Echo reply received."
        elif result.returncode == 2:
            outcome, detail = Outcome.UNAVAILABLE, "Check ping permissions and local routing."
    except subprocess.TimeoutExpired:
        outcome, detail = Outcome.TIMEOUT, "Timed out. " + detail
    except OSError:
        outcome, detail = (
            Outcome.UNAVAILABLE,
            f"Check installation and permissions for {command[0]}.",
        )
    return Attempt(
        outcome=outcome,
        elapsed_ms=round((time.monotonic() - start) * 1000, 3),
        protocol_ms=protocol,
        answers=answers,
        detail=detail,
    )


def _probe(target: str, timeout: float, retries: int, hostname: str = "") -> Probe:
    attempts = [_attempt(target, timeout, hostname) for _ in range(retries + 1)]
    good = [a for a in attempts if a["outcome"] == Outcome.SUCCESS]
    representative = (good or attempts)[-1]
    intermittent = 0 < len(good) < len(attempts)
    return Probe(
        target=target,
        ok=bool(good),
        latency_ms=representative["elapsed_ms"],
        protocol_ms=representative["protocol_ms"],
        answers=representative["answers"],
        detail="Intermittent failure. Check individual attempts."
        if intermittent
        else representative["detail"],
        attempts=attempts,
        intermittent=intermittent,
    )


def _classify(
    state: Snapshot, gateways: list[Probe], remote: Probe | None, dns: list[Probe]
) -> tuple[Connectivity, Health]:
    probes = gateways + ([remote] if remote else []) + dns
    tested = [p for p in probes if any(a["outcome"] != Outcome.UNAVAILABLE for a in p["attempts"])]
    if not tested:
        return Connectivity.UNTESTED, Health.UNTESTED
    if remote and remote["ok"]:
        level = Connectivity.INTERNET
    elif any(p["ok"] for p in gateways) or any(
        not ip_address(p["target"]).is_loopback
        and any(
            a["outcome"] in (Outcome.SUCCESS, Outcome.NXDOMAIN, Outcome.NO_IPV4, Outcome.SERVFAIL)
            for a in p["attempts"]
        )
        for p in dns
    ):
        level = Connectivity.LOCAL
    elif (
        not state["preferred"]
        and not state.get("lan")
        and not state.get("vpn")
        and not state["defaults"]
        and not state["warnings"]
    ):
        return Connectivity.OFFLINE, Health.OFFLINE
    else:
        level = Connectivity.UNTESTED
    degraded = any(not p["ok"] or p["intermittent"] for p in probes)
    return level, Health.DEGRADED if degraded else Health.HEALTHY


def diagnose(
    state: Snapshot,
    hostname: str = "example.com",
    internet: str | None = None,
    timeout: float = 3,
    *,
    retries: int = 0,
    include_upstream: bool = False,
) -> Report:
    """! @brief Test each visible resolver even if an earlier one fails.

    @param state Local observations.
    @param hostname DNS A query name.
    @param internet Optional numeric IPv4 echo target.
    @param timeout Per-command limit in seconds.
    @param retries Additional samples per target, zero through four.
    @param include_upstream Explicitly query visible upstream servers.
    @return Individual evidence and suggested checks.
    """
    if (
        not 0 < timeout <= 60
        or len(hostname) > 254
        or not all(
            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,62}", part)
            for part in hostname.removesuffix(".").split(".")
        )
    ):
        raise ValueError("Invalid hostname or timeout")
    if type(retries) is not int or not 0 <= retries <= 4:
        raise ValueError("Retries must be an integer from zero to four")
    remote = _probe(internet, timeout, retries) if internet is not None else None
    gateways = [_probe(g, timeout, retries) for g in state["gateways"]]
    servers = state["dns"] + (state.get("upstream_dns", []) if include_upstream else [])
    dns = [_probe(server, timeout, retries, hostname) for server in dict.fromkeys(servers)]
    connectivity, health = _classify(state, gateways, remote, dns)
    advice = state["warnings"].copy()
    if not state["defaults"]:
        advice.append("Check default routes and VPN policy for the destination.")
    if remote and not remote["ok"]:
        advice.append(
            "Numeric reachability failed independently of DNS. Verify routing and ICMP policy."
        )
    if not dns:
        advice.append("Check resolver configuration.")
    elif not any(p["ok"] for p in dns):
        advice.append(
            "Check DNS and the requested A record."
            if remote and remote["ok"]
            else "No DNS answers. Verify network paths to the resolvers."
        )
    elif not all(p["ok"] for p in dns):
        advice.append("Some resolvers failed. Check reachability and resolver order.")
    if any(p["intermittent"] for p in gateways + dns + ([remote] if remote else [])):
        advice.append("Intermittent results. Compare attempts and protocol timings.")
    return Report(
        connectivity=connectivity,
        health=health,
        gateways=gateways,
        internet=remote,
        hostname=hostname,
        resolvers=dns,
        advice=advice,
    )
