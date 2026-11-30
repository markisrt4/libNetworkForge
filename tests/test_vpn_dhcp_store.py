"""Tests for protected DHCP configuration storage."""

from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from uuid import UUID

import pytest

from networkforge.vpn_client_plan import ClientPlan
from networkforge.vpn_dhcp_store import DhcpDnsStore
from networkforge.vpn_firewall import VpnForwardPolicy
from networkforge.vpn_policy_routes import plan_policy_routes
from networkforge.vpn_provisioning import VpnProvisioningError
from networkforge.vpn_routes import VpnRoutePlan

OWNER = UUID(int=1)
POLICY = VpnForwardPolicy("wlan0", "wg0", protect_dns=True)
ROUTES = VpnRoutePlan("wg0", (IPv4Network("0.0.0.0/0"),))
PLAN = ClientPlan(
    POLICY,
    ROUTES,
    plan_policy_routes(POLICY, ROUTES, 1000, 2000),
    1000,
    2000,
    (IPv4Address("10.8.0.1"),),
)


def test_install_verify_remove(tmp_path: Path) -> None:
    store = DhcpDnsStore(tmp_path, dedicated_host=True)
    path = store.install(PLAN, OWNER)
    assert path.stat().st_mode & 0o777 == 0o600
    assert store.install(PLAN, OWNER) == path
    store.verify(PLAN, OWNER)
    store.remove(PLAN, OWNER)
    assert not path.exists()


def test_requires_dedicated_host(tmp_path: Path) -> None:
    with pytest.raises(VpnProvisioningError, match="dedicated host"):
        DhcpDnsStore(tmp_path).install(PLAN, OWNER)
    assert not list(tmp_path.iterdir())


def test_foreign_owner_rejected(tmp_path: Path) -> None:
    store = DhcpDnsStore(tmp_path, dedicated_host=True)
    path = store.install(PLAN, OWNER)
    original = path.read_bytes()
    with pytest.raises(VpnProvisioningError, match="Conflicting"):
        store.install(PLAN, UUID(int=2))
    with pytest.raises(VpnProvisioningError, match="differs"):
        store.remove(PLAN, UUID(int=2))
    assert path.read_bytes() == original


def test_modified_fragment_retained(tmp_path: Path) -> None:
    store = DhcpDnsStore(tmp_path, dedicated_host=True)
    path = store.install(PLAN, OWNER)
    path.write_text("foreign\n", encoding="utf-8")
    with pytest.raises(VpnProvisioningError, match="differs"):
        store.remove(PLAN, OWNER)
    assert path.exists()


def test_untrusted_directory_rejected(tmp_path: Path) -> None:
    tmp_path.chmod(0o777)
    with pytest.raises(VpnProvisioningError, match="Untrusted"):
        DhcpDnsStore(tmp_path, dedicated_host=True).install(PLAN, OWNER)


def test_missing_fragment_rejected(tmp_path: Path) -> None:
    with pytest.raises(VpnProvisioningError, match="differs"):
        DhcpDnsStore(tmp_path, dedicated_host=True).verify(PLAN, OWNER)
