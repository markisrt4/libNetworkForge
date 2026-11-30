"""Opt-in active NetworkManager WireGuard acceptance on a disposable VM."""

import os
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from networkforge.profile_lifecycle import ProfileLifecycle, run_nmcli
from networkforge.profile_store import ProfileStore
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_nm_runtime import ManagedTunnelRuntime
from networkforge.vpn_provisioning import vpn_profile_uuid

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_NM_ACTIVE_TESTS") != "1",
    reason="Explicit active NetworkManager acceptance opt-in required",
)


def test_managed_encrypted_tunnel(tmp_path: Path) -> None:
    if os.geteuid() != 0 or not all(shutil.which(t) for t in ("nmcli", "ip", "wg", "ping")):
        pytest.fail("Active acceptance requires root, nmcli, ip, wg and ping")

    def run(*args: str, data: str | None = None) -> str:
        return subprocess.run(
            args, input=data, capture_output=True, text=True, check=True, timeout=20
        ).stdout.strip()

    token = uuid4().hex[:8]
    ns = "nf-peer-" + token
    wan = "nw" + token
    interface = "nt" + token
    source = tmp_path / "source.conf"
    profile = VpnProfileConfig(
        "test-" + token, interface, VpnProtocol.WIREGUARD, VpnRole.CLIENT, source
    )
    identifier = vpn_profile_uuid(profile)
    store = ProfileStore(Path("/run/NetworkManager/system-connections"))
    lifecycle = ProfileLifecycle(store)
    tunnel = ManagedTunnelRuntime(lifecycle, profile)
    # Refuse overlapping test networks before making any host changes.
    for address in ("198.18.253.2", "198.19.253.2"):
        route = run("ip", "-4", "route", "get", address)
        if " via " not in route:
            pytest.fail("Test subnet already has a directly connected route")
    defaults = run("ip", "-4", "route", "show", "default")
    defaults6 = run("ip", "-6", "route", "show", "default")
    assert identifier not in lifecycle._uuids()
    assert not store.path_for(profile).exists()
    assert not Path("/sys/class/net", wan).exists()
    assert not Path("/sys/class/net", interface).exists()
    run("ip", "netns", "add", ns)
    try:
        run("ip", "link", "add", wan, "type", "veth", "peer", "name", "eth0", "netns", ns)
        run_nmcli(["device", "set", wan, "managed", "no"])
        run("ip", "addr", "add", "198.18.253.1/30", "dev", wan)
        run("ip", "link", "set", wan, "up")
        run("ip", "-n", ns, "addr", "add", "198.18.253.2/30", "dev", "eth0")
        run("ip", "-n", ns, "link", "set", "eth0", "up")
        run("ip", "-n", ns, "link", "set", "lo", "up")
        run("ip", "-n", ns, "link", "add", "wg0", "type", "wireguard")
        run("ip", "-n", ns, "addr", "add", "198.19.253.2/30", "dev", "wg0")
        private = run("wg", "genkey")
        public = run("wg", "pubkey", data=private + "\n")
        peer_private = run("wg", "genkey")
        peer_public = run("wg", "pubkey", data=peer_private + "\n")
        run(
            "ip",
            "netns",
            "exec",
            ns,
            "wg",
            "set",
            "wg0",
            "private-key",
            "/dev/stdin",
            "listen-port",
            "51820",
            "peer",
            public,
            "allowed-ips",
            "198.19.253.1/32",
            data=peer_private + "\n",
        )
        run("ip", "-n", ns, "link", "set", "wg0", "up")
        source.touch(mode=0o600, exist_ok=False)
        source.write_text(
            f"[Interface]\nPrivateKey = {private}\nAddress = 198.19.253.1/30\n"
            f"[Peer]\nPublicKey = {peer_public}\nAllowedIPs = 0.0.0.0/0\n"
            "Endpoint = 198.18.253.2:51820\n"
        )
        lifecycle.install(profile)
        with store.lifecycle_lock():
            tunnel.start()
            assert tunnel.is_active()
            assert "198.19.253.1/30" in run("ip", "-4", "addr", "show", "dev", interface)
            assert run("ip", "-4", "route", "show", "default") == defaults
            assert run("ip", "-6", "route", "show", "default") == defaults6
            run("ping", "-4", "-I", interface, "-c", "2", "-W", "3", "198.19.253.2")
            handshake = run("wg", "show", interface, "latest-handshakes").split()
            assert len(handshake) == 2 and int(handshake[1]) > 0
            tunnel.stop()
            assert not tunnel.is_active()
    finally:
        try:
            if identifier in lifecycle._uuids():
                with store.lifecycle_lock():
                    tunnel.stop()
                lifecycle.remove(profile)
        finally:
            try:
                if Path("/sys/class/net", wan).exists():
                    run("ip", "link", "delete", wan)
            finally:
                run("ip", "netns", "delete", ns)
                source.unlink(missing_ok=True)
    assert run("ip", "-4", "route", "show", "default") == defaults
    assert run("ip", "-6", "route", "show", "default") == defaults6
