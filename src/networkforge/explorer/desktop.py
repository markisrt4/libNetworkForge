"""! @brief Optional native Explorer launcher with no HTTP listener."""

import argparse
import asyncio
import os
import re
import sys
from concurrent.futures import TimeoutError as FutureTimeout
from importlib import import_module
from pathlib import Path
from threading import BoundedSemaphore, Lock, Thread
from typing import Any

from ..discovery import snapshot
from .policy import Policy
from .services import Services


class NativeBridge:
    """! @brief Expose only the bounded request method to the native frontend."""

    def __init__(self, policy: Policy) -> None:
        """! @brief Allocate a dedicated service loop.

        @param self Bridge instance.
        @param policy Trusted operator settings.
        """
        from .bridge import dispatch

        self._dispatch = dispatch
        self._loop = asyncio.new_event_loop()
        self._services = Services(policy, snapshot)
        self._slots = BoundedSemaphore(8)
        self._gate = Lock()
        self._closed = False
        self._thread = Thread(target=self._loop.run_forever, name="explorer-services")
        self._thread.start()

    def request(self, path: str, method: str, body: str) -> dict[str, Any]:
        """! @brief Submit one validated operation from the native UI.

        @param self Bridge instance.
        @param path Operation identifier.
        @param method Operation verb.
        @param body JSON options.
        @return Response envelope.
        """
        if not all(isinstance(value, str) for value in (path, method, body)):
            return {"ok": False, "status": 422, "error": "Invalid request."}
        if not self._slots.acquire(blocking=False):
            return {"ok": False, "status": 429, "error": "Too many requests."}
        try:
            with self._gate:
                if self._closed:
                    return {"ok": False, "status": 503, "error": "Explorer is closing."}
                future = asyncio.run_coroutine_threadsafe(
                    self._dispatch(self._services, path, method, body), self._loop
                )
            try:
                return future.result(timeout=16)
            except FutureTimeout:
                future.cancel()
                return {"ok": False, "status": 504, "error": "Operation timed out."}
        finally:
            self._slots.release()

    def _close(self) -> None:
        with self._gate:
            if self._closed:
                return
            self._closed = True
        for _ in range(8):
            self._slots.acquire()
        future = asyncio.run_coroutine_threadsafe(self._shutdown(), self._loop)
        try:
            future.result()
        finally:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join()
            self._loop.close()
            for _ in range(8):
                self._slots.release()

    async def _shutdown(self) -> None:
        await self._services.close()
        await self._loop.shutdown_asyncgens()
        await self._loop.shutdown_default_executor()


def main() -> int:
    """! @brief Launch the optional native frontend.

    @return Process exit status.
    """
    parser = argparse.ArgumentParser(description="NetworkForge Explorer desktop")
    parser.add_argument("--allow", action="append", default=[], metavar="CIDR")
    args = parser.parse_args()
    try:
        policy = Policy(allowed=tuple(args.allow))
        webview = import_module("webview")
        import_module("pydantic")
    except (ImportError, ValueError) as exc:
        print(f"Desktop unavailable: {exc}. Install libNetworkForge[desktop].", file=sys.stderr)
        return 1
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("Desktop requires a graphical Linux session.", file=sys.stderr)
        return 1
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    storage = config / "networkforge" / "explorer" / "webview"
    storage.mkdir(mode=0o700, parents=True, exist_ok=True)
    html = desktop_html()
    bridge = NativeBridge(policy)
    try:
        webview.settings["ALLOW_DOWNLOADS"] = False
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
        webview.create_window("NetworkForge Explorer", html=html, js_api=bridge)
        webview.start(http_server=False, debug=False, private_mode=False, storage_path=str(storage))
    finally:
        bridge._close()
    return 0


def desktop_html() -> str:
    """! @brief Render packaged frontend without external asset requests.

    @return Self-contained native document.
    """
    root = Path(__file__).parent / "static"
    html = (root / "index.html").read_text(encoding="utf-8")
    for name in ("brand.css", "style.css"):
        html = html.replace(
            f'<link rel="stylesheet" href="/assets/{name}" />',
            "<style>" + (root / name).read_text(encoding="utf-8") + "</style>",
        )
    for name in ("transport.js", "app.js"):
        html = html.replace(
            f'<script src="/assets/{name}" defer></script>',
            "<script>" + (root / name).read_text(encoding="utf-8") + "</script>",
        )
    html = html.replace("<html lang=\"en\">", '<html lang="en" data-desktop="true">')
    html = html.replace(
        "<head>",
        '<head><meta http-equiv="Content-Security-Policy" '
        'content="default-src \'none\'; script-src \'unsafe-inline\'; '
        "style-src 'unsafe-inline'; img-src data:; connect-src 'none'; "
        "object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'\">",
    )
    # Inline packaged scripts execute after the body is available.
    head, body = html.split("</head>", 1)
    scripts = re.findall(r"<script>.*?</script>", head, flags=re.DOTALL)
    head = re.sub(r"<script>.*?</script>", "", head, flags=re.DOTALL)
    html = head + "</head>" + body.replace("</body>", "\n".join(scripts) + "</body>")
    return html
