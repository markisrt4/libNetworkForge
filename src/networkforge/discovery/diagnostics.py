"""! @brief Independent bounded reachability and DNS tests."""

import re
import subprocess
import time
from ipaddress import IPv4Address, ip_address
from typing import TypedDict

from .inspection import Snapshot


class Probe(TypedDict):
    """! @brief One timed probe with advice."""

    target: str
    ok: bool
    latency_ms: float
    answers: list[str]
    detail: str


class Report(TypedDict):
    """! @brief Independent connectivity observations."""

    gateways: list[Probe]
    internet: Probe | None
    hostname: str
    resolvers: list[Probe]
    advice: list[str]


def _probe(target: str, timeout: float, hostname: str = "") -> Probe:
    start = time.monotonic()
    answers: list[str] = []
    ok = False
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
            "+short",
        ]
        detail = "No IPv4 answer. Check the DNS server and hostname."
    else:
        command = ["ping", "-n", "-c", "1", str(IPv4Address(target))]
        detail = "No echo reply. Check routes, permissions and ICMP filtering."
    try:
        result = subprocess.run(
            command, check=False, capture_output=True, text=True, timeout=timeout, errors="replace"
        )
        if result.returncode == 0:
            for line in result.stdout.splitlines() if hostname else []:
                try:
                    answers.append(str(IPv4Address(line.strip())))
                except ValueError:
                    continue
            ok = bool(answers) or not hostname
            if ok:
                detail = "IPv4 answer received." if hostname else "Echo reply received."
    except subprocess.TimeoutExpired:
        detail = "Timed out. " + detail
    except OSError:
        detail = f"Check installation and permissions for {command[0]}."
    return Probe(
        target=target,
        ok=ok,
        latency_ms=round((time.monotonic() - start) * 1000, 3),
        answers=answers,
        detail=detail,
    )


def diagnose(
    state: Snapshot, hostname: str = "example.com", internet: str | None = None, timeout: float = 3
) -> Report:
    """! @brief Test each visible resolver even if an earlier one fails.

    @param state Local observations.
    @param hostname DNS A query name.
    @param internet Optional numeric IPv4 echo target.
    @param timeout Per-command limit in seconds.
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
    remote = _probe(internet, timeout) if internet is not None else None
    gateways = [_probe(g, timeout) for g in state["gateways"]]
    dns = [_probe(server, timeout, hostname) for server in state["dns"]]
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
    return Report(
        gateways=gateways, internet=remote, hostname=hostname, resolvers=dns, advice=advice
    )
