"""Optional Chromium smoke test. Intercept every request with local fixtures."""

from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path("products/impact-vpn/web")
bad = "<img src=x onerror=alert(1)>"
state = {"phase": "idle", "networks": [], "saved": {}, "internet": False}
calls = []


def route(r):
    path = r.request.url.split("/", 3)[3]
    if path.startswith("api/"):
        action = path.split("/")[-1]
        calls.append((action, r.request.post_data))
        if action == "scan":
            state["networks"] = [{"name": bad, "id": "sample", "security": "wpa-psk", "signal": 72}]
        if action == "connect":
            state["phase"] = "connect"
        if action == "cancel":
            state.update(phase="idle", error="cancelled")
        r.fulfill(json=state)
    else:
        r.fulfill(path=root / path)


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path="/usr/bin/chromium")
    page = browser.new_page(viewport={"width": 360, "height": 740})
    page.set_default_timeout(4000)
    page.route("**/*", route)
    page.on("pageerror", lambda error: print(error))
    page.goto("https://device.example/internet.html")
    page.locator("#nearby button").click()
    assert not page.locator("img").count()
    page.locator("#key").fill("synthetic")
    page.locator("#reveal").click()
    page.get_by_role("button", name="Connect", exact=True).click()
    page.locator("#stop").wait_for()
    assert page.locator("#key").input_value() == ""
    page.locator("#stop").click()
    page.get_by_text("Cancelled.").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto("http://device.example/internet.html")
    assert page.locator("#key").is_disabled() and page.locator("#settings").is_hidden()
    print("Mobile flow OK", [a for a, b in calls])
    browser.close()
