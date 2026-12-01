"""Test common NetworkManager operations with an isolated command runner."""

from unittest.mock import Mock, call

import pytest

from networkforge.nm_backend import LifecycleError, NetworkManagerBackend


@pytest.mark.parametrize("active", [True, False])
def test_deactivate(active: bool) -> None:
    runner = Mock(side_effect=["owned\n", "", ""] if active else ["", ""])
    backend = NetworkManagerBackend(runner)
    backend.deactivate("owned", error="remains active")
    query = call(["-t", "-f", "UUID", "connection", "show", "--active"])
    expected = [query, call(["connection", "down", "uuid", "owned"]), query]
    assert runner.call_args_list == (expected if active else [query, query])


def test_deactivate_failure() -> None:
    runner = Mock(side_effect=["owned\n", "", "owned\n"])
    with pytest.raises(LifecycleError, match="remains active"):
        NetworkManagerBackend(runner).deactivate("owned", error="remains active")


def test_discovery() -> None:
    runner = Mock(side_effect=["owned:/path:a\nforeign:/other\n", "owned:eth0,wlan0\n"])
    backend = NetworkManagerBackend(runner)
    assert backend._filenames("owned") == ["/path:a"]
    assert backend._active_devices() == {"owned": {"eth0", "wlan0"}}


def test_invalid_active_response() -> None:
    with pytest.raises(LifecycleError, match="Invalid active connection"):
        NetworkManagerBackend(Mock(return_value="invalid"))._active_devices()
