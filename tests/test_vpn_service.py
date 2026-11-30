"""! @brief Verify service shutdown without modifying host networking."""

from unittest.mock import MagicMock, patch

import pytest

from networkforge.vpn_service import isolate, run_service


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
