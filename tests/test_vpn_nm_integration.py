"""Opt-in acceptance tests against a running NetworkManager instance."""

import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from networkforge.profile_lifecycle import run_nmcli
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_nm_settings import verify_loaded_settings
from networkforge.vpn_provisioning import vpn_profile_uuid
from networkforge.wireguard_keyfile import render_wireguard

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_NM_TESTS") != "1",
    reason="Explicit NetworkManager acceptance opt-in required",
)


@pytest.mark.parametrize("dual_stack", [False, True])
def test_inactive_wireguard_profile(tmp_path: Path, dual_stack: bool) -> None:
    if os.geteuid() != 0 or not shutil.which("nmcli"):
        pytest.fail("NetworkManager acceptance requires root and nmcli")
    token = uuid4().hex[:10]
    interface = "nf" + token
    profile = VpnProfileConfig(
        "test-" + token,
        interface,
        VpnProtocol.WIREGUARD,
        VpnRole.CLIENT,
        tmp_path / "source.conf",
    )
    identifier = vpn_profile_uuid(profile)
    addresses = "10.77.0.2/24, fd77::2/64" if dual_stack else "10.77.0.2/24"
    allowed = "0.0.0.0/0, ::/0" if dual_stack else "0.0.0.0/0"
    content = (
        "[Interface]\n"
        "PrivateKey = AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=\n"
        f"Address = {addresses}\n"
        "[Peer]\n"
        "PublicKey = AQIDBAUGBwgJCgsMDQ4PEBESExQVFhcYGRobHB0eHyA=\n"
        f"AllowedIPs = {allowed}\n"
        "Endpoint = 192.0.2.1:51820\n"
    )
    path = Path("/run/NetworkManager/system-connections") / f"nf-test-{token}.nmconnection"
    assert identifier not in run_nmcli(["-g", "UUID", "connection", "show"]).splitlines()
    assert not Path("/sys/class/net", interface).exists()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(render_wireguard(profile, content))
        run_nmcli(["connection", "load", str(path)])
        verify_loaded_settings(run_nmcli, identifier, interface)
        assert (
            identifier
            not in run_nmcli(["-g", "UUID", "connection", "show", "--active"]).splitlines()
        )
        assert not Path("/sys/class/net", interface).exists()
    finally:
        try:
            if identifier in run_nmcli(["-g", "UUID", "connection", "show"]).splitlines():
                run_nmcli(["connection", "delete", "uuid", identifier])
        finally:
            path.unlink(missing_ok=True)
