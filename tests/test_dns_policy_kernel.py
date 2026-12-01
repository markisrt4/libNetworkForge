"""! @brief Qualify local DNS routing selectors against the Linux kernel."""

import json
import os
import shutil
import subprocess
from uuid import uuid4

import pytest

from networkforge.dns.policy import plan_local_dns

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
            selected = {
                rule["priority"]: rule for rule in rules if 2010 <= rule["priority"] <= 2013
            }
            expected = {2010, 2011, 2012, 2013} if version in families else {2011, 2013}
            assert set(selected) == expected
            for priority, rule in selected.items():
                assert rule["iif"] == "lo"
                assert str(rule["ipproto"]) in (
                    {"udp", "17", "ipproto-17"} if priority < 2012 else {"tcp", "6", "ipproto-6"}
                )
                assert str(rule["dport"]) == "53"
                if priority % 2:
                    assert str(rule["action"]) in {"unreachable", "7"}
                else:
                    assert str(rule["table"]) == "1000"
        for command in plan.deactivate:
            run(*command)
        for version in (4, 6):
            rules = json.loads(run("ip", f"-{version}", "-N", "-j", "rule", "show"))
            assert {rule["priority"] for rule in rules if 2010 <= rule["priority"] <= 2013} == {
                2011,
                2013,
            }
    finally:
        subprocess.run(["ip", "netns", "delete", namespace], check=True, timeout=15)
