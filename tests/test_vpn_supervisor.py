"""! @brief Exercise VPN supervision without network hardware."""

from unittest.mock import Mock

import pytest

from networkforge.vpn_health import HandshakeHealth, parse_handshake
from networkforge.vpn_supervisor import VpnSupervisor


@pytest.mark.parametrize("output", ["", "peer 0", "peer invalid", "peer 1001", "a 900\nb 900"])
def test_invalid_handshake(output: str) -> None:
    assert not parse_handshake(output, 1000).healthy


def test_handshake_age() -> None:
    assert parse_handshake("peer 900", 1000) == HandshakeHealth(100, True)
    assert parse_handshake("peer 800", 1000) == HandshakeHealth(200, False)


def test_protection_failure_isolates() -> None:
    callbacks = Mock()
    callbacks.verify.return_value = False
    supervisor = VpnSupervisor(
        callbacks.inspect, callbacks.verify, callbacks.recover, callbacks.resume, callbacks.isolate
    )
    assert not supervisor.tick(0)
    assert callbacks.isolate.call_count == 2
    callbacks.recover.assert_called_once_with()
    callbacks.resume.assert_not_called()
    assert not supervisor.tick(1)
    callbacks.resume.assert_not_called()


def test_retry_grace_and_reset() -> None:
    callbacks = Mock()
    callbacks.verify.return_value = True
    callbacks.inspect.return_value = HandshakeHealth(None, False)
    supervisor = VpnSupervisor(
        callbacks.inspect, callbacks.verify, callbacks.recover, callbacks.resume, callbacks.isolate
    )
    assert not supervisor.tick(0)
    assert not supervisor.tick(10)
    callbacks.resume.assert_called_once_with()
    assert not supervisor.tick(30)
    assert callbacks.resume.call_count == 2
    callbacks.inspect.return_value = HandshakeHealth(1, True)
    assert supervisor.tick(31)
    assert supervisor.failures == 0


def test_failed_recovery_retains_backoff() -> None:
    callbacks = Mock()
    callbacks.verify.return_value = True
    callbacks.inspect.return_value = HandshakeHealth(None, False)
    callbacks.recover.side_effect = RuntimeError("failed")
    supervisor = VpnSupervisor(
        callbacks.inspect, callbacks.verify, callbacks.recover, callbacks.resume, callbacks.isolate
    )
    with pytest.raises(RuntimeError, match="failed"):
        supervisor.tick(0)
    assert not supervisor.tick(1)
    callbacks.resume.assert_not_called()


def test_recovery_must_restore_verified_protection() -> None:
    callbacks = Mock()
    callbacks.verify.side_effect = [False, True]
    supervisor = VpnSupervisor(
        callbacks.inspect, callbacks.verify, callbacks.recover, callbacks.resume, callbacks.isolate
    )
    assert not supervisor.tick(0)
    assert [call[0] for call in callbacks.mock_calls] == [
        "verify",
        "isolate",
        "recover",
        "verify",
        "resume",
    ]
