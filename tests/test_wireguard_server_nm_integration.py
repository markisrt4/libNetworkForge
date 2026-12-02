"""! @brief Opt-in server lifecycle acceptance against NetworkManager and the kernel."""

import os
import shutil
from ipaddress import ip_interface
from uuid import uuid4

import pytest

from networkforge.keyfile_store import KeyfileStore
from networkforge.vpn_config import VpnProfileConfig, VpnProtocol, VpnRole
from networkforge.vpn_if import VpnState
from networkforge.vpn_server_config import VpnServerConfig
from networkforge.vpn_server_policy import ServerAccess
from networkforge.vpn_server_store import ServerStore
from networkforge.wireguard_server_admin import WireGuardServerAdmin

pytestmark = pytest.mark.skipif(
    os.environ.get("NETWORKFORGE_NM_TESTS") != "1",
    reason="NetworkManager acceptance is opt-in",
)


def test_managed_server_recovery_and_revocation(tmp_path):
    if os.geteuid() != 0 or not all(shutil.which(t) for t in ("nmcli", "wg", "nft", "ip")):
        pytest.fail("Server acceptance requires root with NetworkManager, wg, nft and iproute2")
    token = uuid4().hex[:10]
    store = ServerStore(tmp_path / "server")
    profiles = KeyfileStore()
    admin = WireGuardServerAdmin(store, profiles)
    profile = VpnProfileConfig(
        "accept-" + token, "nf" + token, VpnProtocol.WIREGUARD, VpnRole.SERVER, store.path
    )
    config = VpnServerConfig(
        profile, 51839, (ip_interface("10.247.231.1/29"), ip_interface("fd93:f012:7ef4::1/64"))
    )
    try:
        admin.install(config, ServerAccess("lo"))
        admin.enroll("device")
        with store.lock():
            runtime = admin.runtime(admin.load())
            assert runtime.get_status().state is VpnState.INACTIVE
            runtime.start()
            assert runtime.get_status().policy_verified
            runtime.firewall.remove()
            assert runtime.get_status().state is VpnState.FAILED
            runtime.start()
            assert runtime.get_status().policy_verified
        admin.change_peer("device", revoke=True)
        with store.lock():
            state = admin.load()
            assert state.peers[0].revoked
            runtime = admin.runtime(state)
            assert runtime.get_status().policy_verified
            runtime.stop()
            assert runtime.get_status().state is VpnState.INACTIVE
    finally:
        with store.lock():
            if store.path.exists():
                runtime = admin.runtime(admin.load())
                runtime.remove()
                assert not runtime.path.exists()
