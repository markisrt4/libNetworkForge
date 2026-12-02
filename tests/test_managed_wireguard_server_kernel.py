"""! @brief Opt-in Linux namespace coverage for the managed server policy."""

import os
import shutil
import subprocess
from dataclasses import replace
from ipaddress import ip_interface, ip_network
from pathlib import Path
from uuid import uuid4

import pytest

from networkforge.firewall.table import NftTable
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_firewall import VpnForwardPolicy, render_forward_guard
from networkforge.vpn_peer_allocation import allocate_peer
from networkforge.vpn_server_config import VpnServerConfig
from networkforge.vpn_server_policy import ServerAccess
from networkforge.wireguard_keys import generate_key_pair, generate_preshared_key
from networkforge.wireguard_peer_export import render_client_profile
from networkforge.wireguard_server_firewall import render_server_firewall
from networkforge.wireguard_server_state import Enrollment, WireGuardServerState

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_KERNEL_TESTS") != "1", reason="Kernel integration is opt-in"
)


def test_encrypted_dual_stack_forwarding_nat_isolation_and_revocation():
    if os.geteuid() != 0 or not all(shutil.which(t) for t in ("ip", "wg", "nft", "ping")):
        pytest.fail("Server kernel integration requires root, iproute2, wg, nft and ping")
    prefix = f"nf-server-{uuid4().hex[:8]}"
    router, first, second, target = (f"{prefix}-{suffix}" for suffix in ("r", "a", "b", "t"))
    created = []
    table = NftTable("nf_server_test")

    def run(ns, *args, data=None):
        return subprocess.run(
            ["ip", "netns", "exec", ns, *args],
            input=data,
            text=True,
            capture_output=True,
            check=True,
            timeout=15,
        ).stdout

    def link(left, right, peer, local, remote):
        run(
            router,
            "ip",
            "link",
            "add",
            left,
            "type",
            "veth",
            "peer",
            "name",
            right,
            "netns",
            peer,
        )
        for ns, device, address in ((router, left, local), (peer, right, remote)):
            run(ns, "ip", "addr", "add", address, "dev", device)
            run(ns, "ip", "link", "set", device, "up")

    def wireguard(ns, iface, source, addresses):
        run(ns, "ip", "link", "add", iface, "type", "wireguard")
        setconf = "\n".join(line for line in source.splitlines() if not line.startswith("Address="))
        run(ns, "wg", "setconf", iface, "/dev/stdin", data=setconf)
        for address in addresses:
            flags = ("nodad",) if address.version == 6 else ()
            run(ns, "ip", "addr", "add", str(address), "dev", iface, *flags)
        run(ns, "ip", "link", "set", iface, "up")

    def ping(ns, address, *, version="4"):
        return (
            subprocess.run(
                ["ip", "netns", "exec", ns, "ping", f"-{version}", "-c", "1", "-W", "2", address],
                capture_output=True,
                check=False,
                timeout=5,
            ).returncode
            == 0
        )

    config = VpnServerConfig(
        VpnProfileConfig(
            "kernel", "wg-server", VpnProtocol.WIREGUARD, VpnRole.SERVER, Path("/test")
        ),
        51820,
        (ip_interface("10.77.0.1/24"), ip_interface("fd77::1/64")),
        allow_lan=True,
        allow_internet=True,
    )
    access = ServerAccess("wan0", "uplink0", "uplink0", (ip_network("192.168.50.0/24"),), True)
    keys = generate_key_pair()
    a = Enrollment(
        allocate_peer(config, (), "first"), generate_key_pair(), generate_preshared_key()
    )
    b = Enrollment(
        allocate_peer(config, (a.peer,), "second"), generate_key_pair(), generate_preshared_key()
    )
    state = WireGuardServerState(config, access, keys, (a, b))

    try:
        for ns in (router, first, second, target):
            subprocess.run(["ip", "netns", "add", ns], check=True, timeout=15)
            created.append(ns)
            run(ns, "ip", "link", "set", "lo", "up")
        link("wan0", "eth0", first, "198.51.100.1/30", "198.51.100.2/30")
        link("wan1", "eth0", second, "198.51.100.5/30", "198.51.100.6/30")
        link("uplink0", "eth0", target, "203.0.113.1/30", "203.0.113.2/30")
        for ns, addr4, addr6 in (
            (router, "192.168.50.1/24", "2001:db8::1/64"),
            (target, "192.168.50.2/24", "2001:db8::2/64"),
        ):
            dev = "uplink0" if ns == router else "eth0"
            run(ns, "ip", "addr", "add", addr4, "dev", dev)
            run(ns, "ip", "addr", "add", addr6, "dev", dev, "nodad")
        run(router, "sysctl", "-w", "net.ipv4.ip_forward=1", "net.ipv6.conf.all.forwarding=1")
        run(router, "nft", "-f", "-", data=render_server_firewall(table, state))
        wireguard(router, config.profile.interface, state.source(), config.addresses)
        for ns, entry, endpoint in ((first, a, "198.51.100.1"), (second, b, "198.51.100.5")):
            routes = tuple(
                map(
                    ip_network,
                    ("203.0.113.0/30", "192.168.50.0/24", "10.77.0.0/24", "2001:db8::/64"),
                )
            )
            source = render_client_profile(
                config,
                entry.peer,
                entry.keys,
                keys.public_key,
                f"{endpoint}:51820",
                routes,
                entry.preshared,
            )
            addresses = [ip_interface(f"{ip}/{ip.max_prefixlen}") for ip in entry.peer.addresses]
            wireguard(ns, "wg-peer", source, addresses)
            for route in routes:
                run(ns, "ip", "route", "add", str(route), "dev", "wg-peer")

        assert ping(first, "203.0.113.2")
        # The target has no IPv6 route back to the VPN subnet, so this requires source NAT.
        assert ping(first, "2001:db8::2", version="6")
        assert not ping(first, "192.168.50.2")  # LAN traffic has no source NAT.
        run(target, "ip", "route", "add", "10.77.0.0/24", "via", "192.168.50.1")
        assert ping(first, "192.168.50.2")
        assert not ping(second, "203.0.113.2")  # The listener rejects wan1.

        run(
            router,
            "nft",
            "-f",
            "-",
            data=render_forward_guard(VpnForwardPolicy("uplink0", "wg-client")),
        )
        assert not ping(first, "192.168.50.2")
        run(router, "nft", "delete", "table", "inet", "networkforge_vpn")

        # Establish the second handshake on permitted ingress before testing isolation.
        inbound = render_server_firewall(table, state).replace('iifname != "wan0"', 'iifname "lo"')
        run(router, "nft", "-f", "-", data=f"delete table inet {table.name}\n" + inbound)
        assert any(ping(second, "203.0.113.2") for _ in range(5))
        assert not ping(first, "10.77.0.3")
        shared = replace(state, config=replace(config, allow_peer_forwarding=True))
        rules = render_server_firewall(table, shared).replace('iifname != "wan0"', 'iifname "lo"')
        run(router, "nft", "-f", "-", data=f"delete table inet {table.name}\n" + rules)
        assert ping(first, "10.77.0.3")

        run(router, "wg", "set", "wg-server", "peer", a.keys.public_key, "remove")
        assert not ping(first, "203.0.113.2")
        assert ping(second, "203.0.113.2")
    finally:
        for ns in reversed(created):
            subprocess.run(["ip", "netns", "del", ns], check=False, timeout=15)
