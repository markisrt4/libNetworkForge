"""Native bridge lifecycle tests without a graphical backend."""

from networkforge.explorer.desktop import NativeBridge, desktop_html
from networkforge.explorer.policy import Policy


def test_native_bridge_shutdown() -> None:
    bridge = NativeBridge(Policy())
    try:
        assert bridge.request("shell", "GET", "null")["status"] == 404
    finally:
        bridge._close()
    bridge._close()
    assert bridge.request("discovery", "GET", "null")["status"] == 503


def test_desktop_assets_are_embedded() -> None:
    html = desktop_html()
    assert 'data-desktop="true"' in html
    assert "Content-Security-Policy" in html
    assert "connect-src 'none'" in html
    assert "/assets/transport.js" not in html
    assert "/assets/brand.css" not in html
    assert "explorerRequest" in html
