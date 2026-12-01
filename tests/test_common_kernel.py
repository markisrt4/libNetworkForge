"""! @brief Exercise shared Linux networking primitives without VPN dependencies."""

import json
import os
import shutil
import subprocess
from uuid import uuid4

import pytest

from networkforge.firewall.rules import render_ipv4_masquerade
from networkforge.firewall.table import NftTable
from networkforge.routing.plan import plan_isolated_routes

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_KERNEL_TESTS") != "1",
    reason="Explicit kernel integration opt-in required",
)


@pytest.fixture
def namespace():
    if os.geteuid() != 0 or not shutil.which("ip") or not shutil.which("nft"):
        pytest.fail("Kernel tests require root, iproute2 and nftables")
    name = f"nf-common-{uuid4().hex[:10]}"
    subprocess.run(["ip", "netns", "add", name], check=True, timeout=15)
    try:
        def run(*args, input_text=None, check=True):
            return subprocess.run(
                ["ip", "netns", "exec", name, *args],
                input=input_text,
                capture_output=True,
                text=True,
                check=check,
                timeout=15,
            )

        yield run
    finally:
        subprocess.run(["ip", "netns", "delete", name], check=True, timeout=15)


def test_owned_nat_table(namespace):
    table = NftTable("networkforge_common")
    owner = uuid4()
    rules = (
        "table inet networkforge_common {\n"
        + render_ipv4_masquerade("lan0", "wan0", chain="shared_nat")
        + "\n}\n"
    )
    owned = table.owned(rules, owner)
    table.install(owned, lambda text: namespace("nft", "-f", "-", input_text=text))
    before = json.loads(namespace("nft", "-j", "list", "table", "inet", table.name).stdout)
    assert any(
        item.get("chain", {}).get("name") == f"owner_{owner.hex}"
        for item in before["nftables"]
    )
    assert any("masquerade" in str(item.get("rule", {})) for item in before["nftables"])
    with pytest.raises(subprocess.CalledProcessError):
        table.install(owned, lambda text: namespace("nft", "-f", "-", input_text=text))
    after = json.loads(namespace("nft", "-j", "list", "table", "inet", table.name).stdout)
    assert before == after


@pytest.mark.parametrize("version", [4, 6])
def test_isolated_route_lifecycle(namespace, version):
    for interface in ("lan0", "wan0"):
        namespace("ip", "link", "add", interface, "type", "dummy")
        namespace("ip", "link", "set", interface, "up")
    plan = plan_isolated_routes("lan0", "wan0", {version}, 1000, 2000)
    for command in plan.prepare + plan.activate:
        namespace(*command)
    family = f"-{version}"
    routes = json.loads(namespace("ip", family, "-j", "route", "show", "table", "1000").stdout)
    assert len(routes) == 1
    assert routes[0]["dev"] == "wan0"
    for command in plan.deactivate:
        namespace(*command)
    for family in ("-4", "-6"):
        rules = json.loads(namespace("ip", family, "-N", "-j", "rule", "show").stdout)
        assert not any(rule.get("priority") == 2000 for rule in rules)
        assert sum(rule.get("priority") == 2001 for rule in rules) == 1
