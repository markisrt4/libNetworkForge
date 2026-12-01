"""! @brief Verify service shutdown without modifying host networking."""

from unittest.mock import MagicMock, patch

import pytest

from networkforge.nft_forward_guard import FirewallError
from networkforge.vpn_route_executor import RouteExecutionError
from networkforge.vpn_service import initialize, isolate, recover_protection, run_service


def test_isolate_stops_hotspot_before_tunnel() -> None:
    runtime = MagicMock()
    isolate(runtime)
    calls = [call[0] for call in runtime.coordinator.mock_calls]
    assert calls.index("dhcp.stop") < calls.index("tunnel_stop")


def test_isolate_stops_tunnel_on_hotspot_failure() -> None:
    runtime = MagicMock()
    runtime.coordinator.dhcp.stop.side_effect = OSError("failed")
    with pytest.raises(OSError, match="failed"):
        isolate(runtime)
    runtime.coordinator.tunnel_stop.assert_called_once_with()


def test_service_shutdown_restores_handlers() -> None:
    runtime = MagicMock()
    plan = MagicMock()
    with (
        patch("networkforge.vpn_service.initialize"),
        patch("networkforge.vpn_service.Event") as event,
        patch("networkforge.vpn_service.signal.signal") as handler,
        patch("networkforge.vpn_service.VpnSupervisor") as supervisor,
    ):
        event.return_value.is_set.side_effect = [False, True]
        run_service(runtime, plan)
        supervisor.return_value.tick.assert_called_once()
        assert handler.call_count == 4
    runtime.coordinator.dhcp.stop.assert_called_once_with()
    runtime.coordinator.tunnel_stop.assert_called_once_with()
    runtime.coordinator.recover.assert_called_once_with(plan, runtime.owner)


def test_invalid_interval() -> None:
    with pytest.raises(ValueError, match="interval"):
        run_service(MagicMock(), MagicMock(), interval=0)


def test_fresh_start() -> None:
    runtime = MagicMock()
    plan = MagicMock()
    runtime.coordinator.firewall.verify.side_effect = FirewallError("missing")
    initialize(runtime, plan)
    runtime.coordinator.start.assert_called_once_with(plan, runtime.owner)
    runtime.coordinator.resume.assert_not_called()


def test_retained_start() -> None:
    runtime = MagicMock()
    plan = MagicMock()
    runtime.coordinator.routing.require_unused.side_effect = RouteExecutionError("occupied")
    initialize(runtime, plan)
    runtime.coordinator.recover.assert_called_once_with(plan, runtime.owner)
    runtime.coordinator.resume.assert_called_once_with(plan, runtime.owner)
    runtime.coordinator.start.assert_not_called()


def test_boot_guard_start_prepares_routes() -> None:
    runtime = MagicMock()
    plan = MagicMock()
    initialize(runtime, plan)
    runtime.coordinator.routing.prepare.assert_called_once_with(plan.commands)
    runtime.coordinator.dhcp.prepare.assert_called_once_with(plan, runtime.owner)
    runtime.coordinator.resume.assert_called_once_with(plan, runtime.owner)
    runtime.coordinator.recover.assert_not_called()


def test_retained_start_reprepares_dhcp_after_recovery() -> None:
    runtime = MagicMock()
    plan = MagicMock()
    coordinator = runtime.coordinator
    coordinator.routing.require_unused.side_effect = RouteExecutionError("occupied")
    initialize(runtime, plan)
    calls = [entry[0] for entry in coordinator.mock_calls]
    assert calls.index("recover") < calls.index("dhcp.prepare") < calls.index("resume")


def test_failed_dhcp_preparation_prevents_resume() -> None:
    runtime = MagicMock()
    runtime.coordinator.dhcp.prepare.side_effect = OSError("failed")
    with pytest.raises(OSError, match="failed"):
        initialize(runtime, MagicMock())
    runtime.coordinator.resume.assert_not_called()


def test_initialize_requires_dns_protection() -> None:
    runtime = MagicMock()
    plan = MagicMock()
    plan.firewall.protect_dns = False
    with pytest.raises(ValueError, match="DNS isolation"):
        initialize(runtime, plan)
    runtime.coordinator.assert_not_called()
    runtime.coordinator.dhcp.stop.assert_not_called()


def test_foreign_guard_prevents_startup() -> None:
    runtime = MagicMock()
    plan = MagicMock()
    coordinator = runtime.coordinator
    coordinator.firewall.verify.side_effect = FirewallError("foreign guard")
    coordinator.start.side_effect = FirewallError("exclusive creation refused")
    with pytest.raises(FirewallError, match="exclusive creation"):
        initialize(runtime, plan)
    coordinator.dhcp.stop.assert_called_once_with()
    coordinator.tunnel_stop.assert_called_once_with()
    coordinator.resume.assert_not_called()


def test_failed_guard_reverification_prevents_resume() -> None:
    runtime = MagicMock()
    coordinator = runtime.coordinator
    coordinator.firewall.verify.side_effect = [None, FirewallError("guard changed")]
    with pytest.raises(FirewallError, match="guard changed"):
        initialize(runtime, MagicMock())
    coordinator.dhcp.prepare.assert_not_called()
    coordinator.resume.assert_not_called()


def test_recover_missing_guard() -> None:
    runtime = MagicMock()
    plan = MagicMock()
    coordinator = runtime.coordinator
    coordinator.firewall.verify.side_effect = [FirewallError("missing"), None, None]
    recover_protection(runtime, plan)
    coordinator.firewall.install.assert_called_once_with(plan.firewall, runtime.owner)
    coordinator.recover.assert_called_once_with(plan, runtime.owner)
    calls = [entry[0] for entry in coordinator.mock_calls]
    assert calls.index("dhcp.stop") < calls.index("tunnel_stop")
    assert calls.index("tunnel_stop") < calls.index("firewall.install")
    assert calls.index("firewall.install") < calls.index("recover")
    assert calls.index("recover") < calls.index("dhcp.prepare")
    coordinator.resume.assert_not_called()


def test_recover_existing_guard_without_replacement() -> None:
    runtime = MagicMock()
    plan = MagicMock()
    recover_protection(runtime, plan)
    runtime.coordinator.firewall.install.assert_not_called()
    runtime.coordinator.recover.assert_called_once_with(plan, runtime.owner)


def test_recover_foreign_guard_refuses_replacement() -> None:
    runtime = MagicMock()
    coordinator = runtime.coordinator
    coordinator.firewall.verify.side_effect = FirewallError("foreign")
    coordinator.firewall.install.side_effect = FirewallError("already exists")
    with pytest.raises(FirewallError, match="already exists"):
        recover_protection(runtime, MagicMock())
    coordinator.recover.assert_not_called()
    coordinator.dhcp.prepare.assert_not_called()
    coordinator.resume.assert_not_called()


def test_recover_failed_isolation_prevents_guard_installation() -> None:
    runtime = MagicMock()
    coordinator = runtime.coordinator
    coordinator.dhcp.stop.side_effect = OSError("failed")
    with pytest.raises(OSError, match="failed"):
        recover_protection(runtime, MagicMock())
    coordinator.tunnel_stop.assert_called_once_with()
    coordinator.firewall.install.assert_not_called()
    coordinator.recover.assert_not_called()
