"""! @brief Qualify local DNS routing selectors against the Linux kernel."""

import json
import os
import shutil
import subprocess
from uuid import uuid4

import pytest

from networkforge.dns.policy import plan_local_dns
from networkforge.dns.policy_verify import verify_local_dns

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_KERNEL_TESTS") != "1",
    reason="Explicit kernel integration opt-in required",
)


@pytest.mark.parametrize("families", [frozenset({4}), frozenset({4, 6})])
def test_kernel_dns_selectors(families: frozenset[int]) -> None:
    if os.geteuid() != 0 or not shutil.which("ip"):
        pytest.fail("Kernel tests require root and iproute2")
    namespace = f"nf-dns-{uuid4().hex[:12]}"

    def run(*args: str) -> str:
        return subprocess.run(
            ["ip", "netns", "exec", namespace, *args],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        ).stdout

    plan = plan_local_dns(families, 1000, 2010)
    subprocess.run(["ip", "netns", "add", namespace], check=True, timeout=15)
    try:
        run("ip", "link", "set", "lo", "up")
        for command in plan.prepare + plan.activate:
            run(*command)
        for version in (4, 6):
            rules = json.loads(run("ip", f"-{version}", "-N", "-j", "rule", "show"))
            verify_local_dns(rules, table=1000, priority=2010, active=version in families)
        for command in plan.deactivate:
            run(*command)
        for version in (4, 6):
            rules = json.loads(run("ip", f"-{version}", "-N", "-j", "rule", "show"))
            verify_local_dns(rules, table=1000, priority=2010, active=False)
    finally:
        subprocess.run(["ip", "netns", "delete", namespace], check=True, timeout=15)


@pytest.mark.parametrize("version", [4, 6])
@pytest.mark.parametrize("protocol", ["udp", "tcp"])
def test_dns_route_without_firewall(version: int, protocol: str) -> None:
    if os.geteuid() != 0 or not shutil.which("ip"):
        pytest.fail("Kernel tests require root and iproute2")
    namespace = f"nf-dns-{uuid4().hex[:12]}"
    family = f"-{version}"
    destination = "203.0.113.53" if version == 4 else "2001:db8:53::53"

    def run(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["ip", "netns", "exec", namespace, *args],
            capture_output=True,
            text=True,
            check=check,
            timeout=15,
        )

    def lookup(port: str = "53") -> subprocess.CompletedProcess[str]:
        return run(
            "ip",
            family,
            "-j",
            "route",
            "get",
            destination,
            "ipproto",
            protocol,
            "dport",
            port,
            check=False,
        )

    plan = plan_local_dns(frozenset({version}), 1000, 2010)
    subprocess.run(["ip", "netns", "add", namespace], check=True, timeout=15)
    try:
        for interface in ("wan0", "tun0"):
            run("ip", "link", "add", interface, "type", "dummy")
            run("ip", "link", "set", interface, "up")
        for interface, address in (
            ("wan0", "192.0.2.1/24" if version == 4 else "2001:db8:1::1/64"),
            ("tun0", "198.51.100.1/24" if version == 4 else "2001:db8:2::1/64"),
        ):
            run("ip", family, "addr", "add", address, "dev", interface)
        run("ip", family, "route", "add", "default", "dev", "wan0")
        assert json.loads(lookup().stdout)[0]["dev"] == "wan0"
        for command in plan.prepare:
            run(*command)
        assert lookup().returncode != 0
        run("ip", family, "route", "add", "default", "dev", "tun0", "table", "1000")
        for command in plan.activate:
            run(*command)
        assert json.loads(lookup().stdout)[0]["dev"] == "tun0"
        assert json.loads(lookup("443").stdout)[0]["dev"] == "wan0"
        run("ip", family, "route", "del", "default", "dev", "tun0", "table", "1000")
        assert lookup().returncode != 0
        for command in plan.deactivate:
            run(*command)
        assert lookup().returncode != 0
    finally:
        subprocess.run(["ip", "netns", "delete", namespace], check=True, timeout=15)
