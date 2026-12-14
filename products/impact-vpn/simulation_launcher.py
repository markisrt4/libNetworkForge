"""Serve the product assets and only a synthetic device on IPv4 loopback."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from backend.internet_service import InternetService
from simulation.device import Simulation

ROOT = Path(__file__).resolve().parent / "simulation"
WEB = ROOT.parent / "web"
BANNER = """<aside style="padding:12px;text-align:center;background:#153e38;color:#eefffa">
<strong>SIMULATION · No traffic is protected</strong>
<details id="lab"><summary style="padding:12px;cursor:pointer">Demo controls</summary>
<p>Use <b>demo-pass</b> for demo sign-in and Wi-Fi. Never enter real passwords.</p>
<button data-scenario="wired">Plug in cable</button>
<button data-scenario="wireless">Unplug cable</button>
<button data-scenario="authorize">Complete hotel sign-in</button>
<button data-scenario="dns">DNS failure</button>
<button data-scenario="dhcp">Address failure</button>
<button data-scenario="timeout">Connection timeout</button>
<button data-scenario="removed">Remove adapter</button>
<button data-scenario="recover">Restore service</button>
<button data-scenario="off">Disconnect simulated VPN</button>
<a href="/demo.html">Dashboard</a> · <a href="/index.html">Simulated status</a>
</details></aside>"""


class Handler(BaseHTTPRequestHandler):
    server: ThreadingHTTPServer
    device = Simulation()
    service = InternetService(device.transport, device)
    timeout = 5

    def log_message(self, format: str, *args: object) -> None:
        """Avoid recording browser inputs."""

    def send(self, body: bytes, kind: str = "application/json", code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        host = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != host:
            self.send_error(403)
            return
        name = self.path.partition("?")[0][1:] or "demo.html"
        if name == "simulation.js":
            self.send((ROOT / name).read_bytes(), "text/javascript")
            return
        path = WEB / name
        if (
            name != path.name
            or path.is_symlink()
            or not path.is_file()
            or path.suffix not in (".css", ".js", ".html")
        ):
            self.send_error(404)
            return
        if path.suffix == ".html":
            html = (
                path.read_text()
                .replace("<body>", "<body>" + BANNER)
                .replace("</body>", '<script src="/simulation.js"></script></body>')
            )
            self.send(html.encode(), "text/html")
        else:
            self.send(path.read_bytes(), "text/css" if path.suffix == ".css" else "text/javascript")

    def do_POST(self) -> None:
        host = f"127.0.0.1:{self.server.server_port}"
        if (
            self.path != "/simulation"
            or self.headers.get("Host") != host
            or self.headers.get("Origin") != "http://" + host
            or self.headers.get("X-Impact-Simulation") != "1"
        ):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 2048:
                raise ValueError
            args = json.loads(self.rfile.read(size))
            if (
                not isinstance(args, dict)
                or "password" in args
                or not all(isinstance(v, str) for v in args.values())
            ):
                raise ValueError
            action = args.pop("action")
            if "sample" in args:
                args["password"] = {"open": "", "correct": "demo-pass", "wrong": "incorrect"}[
                    args.pop("sample")
                ]
            if action == "scenario":
                data = self.device.request(action, args)
                code = 200
            else:
                result = self.service.execute(action, args)
                data = result.body
                code = {
                    "success": 200,
                    "accepted": 202,
                    "invalid": 400,
                    "busy": 409,
                    "limited": 429,
                    "unavailable": 503,
                }[result.kind]
        except (ValueError, KeyError, RecursionError):
            self.send(b'{"error":"invalid_request"}', code=400)
            return
        self.send(json.dumps(data).encode(), code=code)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    with ThreadingHTTPServer(("127.0.0.1", parser.parse_args().port), Handler) as server:
        print(f"Impact simulation  http://127.0.0.1:{server.server_port}/demo.html", flush=True)
        print("Use demo-pass only. Press Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
