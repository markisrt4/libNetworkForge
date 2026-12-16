"""Native bridge lifecycle tests without a graphical backend."""

from networkforge.explorer.desktop import NativeBridge
from networkforge.explorer.policy import Policy


def test_native_bridge_shutdown() -> None:
    bridge = NativeBridge(Policy())
    try:
        assert bridge.request("shell", "GET", "null")["status"] == 404
    finally:
        bridge._close()
    bridge._close()
    assert bridge.request("discovery", "GET", "null")["status"] == 503
