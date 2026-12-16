"""Synthetic Explorer integration tests. Never run discovery against the test host."""

import asyncio
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi.testclient import TestClient

from networkforge.discovery import address_summary, async_address_summary, cli, summary
from networkforge.explorer import api
from networkforge.explorer.security import Policy

LAN = "10.23.42.0/24"
HEADERS = {"X-NetworkForge": "1"}
BODY = {"cidr": LAN, "authorized": True}
BAD = "<img src=x onerror=alert(1)>"
BASE = "http://127.0.0.1:8080"


@pytest.fixture
def data(monkeypatch):
    link = {
        "name": "home",
        "up": True,
        "state": "UP",
        "virtual": False,
        "kind": "ether",
        "mac": None,
    }
    addr = {"interface": "home", "ip": "10.23.42.5", "prefix": 24, "subnet": LAN}
    route = {
        "destination": "default",
        "table": "main",
        "interface": "home",
        "gateway": "10.23.42.1",
        "source": None,
        "metric": 2,
        "kind": "unicast",
    }
    state = {
        "interfaces": [link],
        "addresses": [addr],
        "routes": [route],
        "defaults": [route],
        "rules": [],
        "gateways": [route["gateway"]],
        "preferred": addr["ip"],
        "lan": addr["ip"],
        "vpn": None,
        "neighbors": [],
        "dns": ["192.0.2.2"],
        "upstream_dns": [],
        "missing_tools": [],
        "warnings": [],
        "observed_at": "2026-01-01T00:00:00+00:00",
    }
    device = {
        "ip": "10.23.42.6",
        "mac": None,
        "vendor": None,
        "hostname": BAD,
        "observed_at": state["observed_at"],
    }
    probe = {
        "target": "192.0.2.2",
        "ok": True,
        "latency_ms": 5,
        "answers": [],
        "detail": "OK",
        "attempts": [],
        "intermittent": False,
        "protocol_ms": 2,
    }
    report = {
        "gateways": [],
        "internet": probe,
        "resolvers": [probe],
        "hostname": "example.invalid",
        "advice": [],
        "health": "healthy",
        "connectivity": "internet",
    }
    monkeypatch.setattr(api, "snapshot", Mock(return_value=state))
    monkeypatch.setattr(api, "scan", AsyncMock(return_value=[device]))
    monkeypatch.setattr(api, "diagnose", Mock(return_value=report))
    return state


@pytest.fixture
def client(data):
    with TestClient(
        api.create_app(Policy(allowed=(LAN,))), base_url=BASE, headers=HEADERS
    ) as session:
        yield session


def test_contract(client):
    assert client.get("/api/v1/health").json() == {"ready": True}
    api.snapshot.assert_not_called()
    for path in (
        "status",
        "addresses",
        "interfaces",
        "routes",
        "gateways",
        "neighbors",
        "dns",
        "connectivity",
        "subnets",
    ):
        response = client.get(api.NET + "/" + path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
    assert client.get(api.NET + "/status").json()["snapshot"]["lan"] == "10.23.42.5"
    assert client.get(api.NET + "/subnets").json() == [{"cidr": LAN, "interface": "home"}]
    assert len(client.get("/openapi.json").json()["paths"]) == 14
    for asset in ("/", "/assets/style.css", "/assets/app.js"):
        r = client.get(asset)
        assert (
            r.status_code == 200
            and "frame-ancestors 'none'" in r.headers["content-security-policy"]
        )
    api.snapshot.assert_called_once()
    api.scan.assert_not_called()
    api.diagnose.assert_not_called()


@pytest.mark.parametrize(
    ("path", "payload", "code"),
    [
        (api.DISC, {"cidr": LAN}, 403),
        (api.DISC, {**BODY, "authorized": 1}, 422),
        (api.DISC, {**BODY, "cidr": "10.23.42.0/24;id"}, 403),
        (api.DISC, {**BODY, "cidr": "192.0.2.0/24"}, 403),
        (api.DISC, {**BODY, "args": ["-sV"]}, 422),
        (api.DISC, {**BODY, "timeout": 121}, 422),
        (api.DIAG, {"internet": "192.0.2.1"}, 422),
        (api.DIAG, {"hostname": "x;id"}, 422),
        (api.DIAG, {"retries": 5}, 422),
        (api.DIAG, {"probe_timeout": 0}, 422),
    ],
)
def test_reject(client, path, payload, code):
    response = client.post(path, json=payload)
    assert response.status_code == response.json()["error"]["status"] == code
    api.scan.assert_not_called()
    api.diagnose.assert_not_called()


def test_disconnected(data, client):
    data["interfaces"][0]["up"] = False
    assert client.post(api.DISC, json=BODY).status_code == 409
    api.scan.assert_not_called()


@pytest.mark.parametrize(
    ("headers", "code"),
    [
        ({"Host": "evil.invalid"}, 400),
        ({"Origin": "https://evil.invalid"}, 403),
        ({"Sec-Fetch-Site": "cross-site"}, 403),
        ({"X-NetworkForge": ""}, 403),
        ({"Content-Type": "text/plain"}, 415),
    ],
)
def test_forgery(client, headers, code):
    assert client.post(api.DISC, json=BODY, headers=headers).status_code == code


def test_bounds(client):
    assert (
        client.post(
            api.DIAG, content=b"x" * 5000, headers={"Content-Type": "application/json"}
        ).status_code
        == 413
    )
    assert client.get(api.DISC + "?cmd=x").status_code == 400
    for _ in range(12):
        response = client.post(api.DISC, json={})
    assert response.status_code == 429


def test_remote(data):
    host = "192.0.2.2"
    password = secrets.token_hex(24)
    with pytest.raises(ValueError):
        Policy(host=host, tls=True)
    with pytest.raises(ValueError):
        Policy(host=host, password=password)
    with pytest.raises(ValueError):
        Policy(allowed=(LAN,), max_addresses=4)
    with pytest.raises(ValueError):
        Policy(allowed=("192.0.2.0/24",))
    with TestClient(
        api.create_app(Policy(host=host, tls=True, password=password)),
        base_url=f"https://{host}:8080",
    ) as c:
        for path in ["/", "/assets/app.js", "/openapi.json", api.NET + "/status"]:
            assert c.get(path).status_code == 401
            assert c.get(path, auth=("explorer", password)).status_code == 200


def finish(c, url):
    for _ in range(150):
        row = c.get(url).json()
        if row["finished_at"]:
            return row
        time.sleep(0.01)
    pytest.fail("Job did not terminate")


@pytest.mark.parametrize("path", [api.DIAG, api.DISC])
def test_lifecycle(client, path):
    response = client.post(path, json=BODY if path == api.DISC else {})
    assert response.status_code == 202
    key = response.json()["id"]
    url = path + "/" + key
    row = finish(client, url)
    assert row["state"] == "completed" and row["result"]
    if path == api.DISC:
        assert client.get(path).json()[0]["result"][0]["hostname"] == BAD
        assert api.scan.call_args.kwargs["expected_interface"] == "home"
        assert client.get(api.DIAG + "/" + key).status_code == 404
    else:
        assert client.get(api.NET + "/connectivity").json()["internet"] == "confirmed"
    assert client.delete(url).json()["state"] == "completed"


def test_shutdown_queue_timeout(data):
    stopped = []

    async def slow(*args, **kwargs):
        try:
            await asyncio.sleep(20)
        finally:
            stopped.append(True)

    api.scan.side_effect = slow
    with TestClient(
        api.create_app(Policy(workers=1, capacity=2, allowed=(LAN,))),
        base_url=BASE,
        headers=HEADERS,
    ) as c:

        def start():
            return api.DISC + "/" + c.post(api.DISC, json={**BODY, "timeout": 1}).json()["id"]

        first = start()
        second = start()
        assert c.get(second).json()["state"] == "queued"
        assert c.post(api.DISC, json=BODY).status_code == 429
        assert c.delete(second).json()["state"] == "cancelled"
        assert finish(c, first)["state"] == "timed_out"
        url = start()
        assert c.get(url).json()["state"] == "running"
        assert c.delete(url).json()["state"] == "cancelled"
        url = start()
        assert c.get(url).json()["state"] == "running"
    assert len(stopped) == 3


def test_failure_expiry(client):
    api.scan.side_effect = api.DiscoveryError("Nmap unavailable")
    key = client.post(api.DISC, json={**BODY, "retention": 1}).json()["id"]
    assert finish(client, api.DISC + "/" + key)["state"] == "failed"
    time.sleep(1.05)
    assert client.get(api.DISC).json() == []


def test_summary(data, monkeypatch):
    monkeypatch.setattr(summary, "snapshot", lambda: data)
    assert asyncio.run(async_address_summary())["interface"] == "home"
    assert address_summary(data)["internet"] == "untested"
    data.update(preferred=None, lan=None, warnings=["Restricted"])
    assert address_summary(data)["local"] == "unknown"
    data.update(warnings=[])
    assert address_summary(data)["local"] == "offline"


def test_cli(monkeypatch, capsys):
    monkeypatch.delenv("NETWORKFORGE_PASSWORD", raising=False)
    monkeypatch.setattr(sys, "argv", ["networkforge-discover", "serve"])
    with patch("uvicorn.run") as launch:
        assert cli.main() == 0
        assert launch.call_args.kwargs["host"] == "127.0.0.1"
        assert not launch.call_args.kwargs["access_log"]
    with patch.object(cli, "import_module", side_effect=ImportError):
        assert cli.main() == 2
        assert "[web]" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--host", "0.0.0.0"])
    assert cli.main() == 2


def test_core_alone():
    root = Path(__file__).resolve().parents[1] / "src"
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            f"import sys; sys.path.insert(0,{str(root)!r}); import networkforge.discovery as d; assert d.preferred_ipv4 and 'fastapi' not in sys.modules",
        ],
        check=True,
    )


def test_browser(data):
    playwright = pytest.importorskip("playwright.sync_api")
    if not (binary := shutil.which("chromium")):
        pytest.skip("Chromium unavailable")
    with (
        TestClient(api.create_app(Policy(allowed=(LAN,))), base_url=BASE) as c,
        playwright.sync_playwright() as pw,
    ):
        browser = pw.chromium.launch(executable_path=binary)
        page = browser.new_page()
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        def intercept(route):
            req = route.request
            assert req.url.startswith(BASE + "/")
            r = c.request(req.method, req.url, headers=req.headers, content=req.post_data_buffer)
            route.fulfill(status=r.status_code, headers=dict(r.headers), body=r.content)

        page.route("**/*", intercept)
        page.goto(BASE)
        page.locator(".metric").first.wait_for()
        page.get_by_role("link", name="Devices", exact=True).click()
        assert page.locator("#scan").is_disabled()
        page.locator("#authorize").check()
        page.locator("#scan").click()
        page.get_by_text(BAD, exact=True).wait_for()
        assert page.locator("img").count() == 0
        page.locator("#search").fill("no match")
        page.get_by_text("No matching observations.").wait_for()
        page.get_by_role("link", name="DNS & diagnostics").click()
        page.locator("#run").click()
        page.get_by_text("Internet connectivity confirmed.", exact=False).first.wait_for()
        page.set_viewport_size({"width": 375, "height": 800})
        for label in ("Interfaces", "Routing", "Topology", "Settings"):
            page.get_by_role("link", name=label, exact=True).click()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator('select[name="theme"]').select_option("dark")
        page.get_by_text("Save settings").click()
        assert page.locator("html").get_attribute("data-theme") == "dark"
        assert not errors
        browser.close()


def test_diagnostic_cancellation(client):
    from threading import Event

    started = Event()
    stopped = Event()

    def cooperative(*args, **kwargs):
        signal = api._stop.get()
        started.set()
        if signal.wait(2):
            stopped.set()
        raise InterruptedError

    api.diagnose.side_effect = cooperative
    key = client.post(api.DIAG, json={}).json()["id"]
    assert started.wait(1)
    assert client.delete(api.DIAG + "/" + key).json()["state"] == "cancelled"
    assert stopped.wait(1)


def test_bad_snapshot(client):
    api.snapshot.return_value = {"private": "Do not echo this"}
    result = client.get(api.NET + "/status")
    assert result.status_code == 500
    assert "private" not in result.text


def test_concurrent_reads(client):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(client.get, [api.NET + "/addresses"] * 8))
    assert all(response.status_code == 200 for response in results)
    api.snapshot.assert_called_once()


def test_serve_remote(monkeypatch, capsys):
    monkeypatch.setattr(
        sys, "argv", ["networkforge-discover", "serve", "--host", "192.0.2.1", "--remote"]
    )
    secret = secrets.token_hex(24)
    monkeypatch.setenv("NETWORKFORGE_PASSWORD", secret)
    assert cli.main() == 2
    assert secret not in capsys.readouterr().out
