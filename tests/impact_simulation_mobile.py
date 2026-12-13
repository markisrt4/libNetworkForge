"""Optional end-to-end test against the actual loopback launcher."""

import subprocess

from playwright.sync_api import sync_playwright

with subprocess.Popen(
    ["bash", "products/impact-vpn/simulate.sh"], stdout=subprocess.PIPE, text=True
) as app:
    try:
        root = app.stdout.readline().split()[-1].rsplit("/", 1)[0]
        with sync_playwright() as toolkit:
            browser = toolkit.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page(viewport={"width": 360, "height": 740})
            page.set_default_timeout(10000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "request",
                lambda r: (
                    errors.append("secret sent") if "demo-pass" in (r.post_data or "") else None
                ),
            )
            page.goto(root + "/demo.html")
            page.get_by_text("No internet connection").wait_for()
            page.locator('a[href="internet.html"]').click()
            page.fill("#admin-password", "demo-pass")
            page.click("#admin-login button")
            page.locator("#nearby button").first.click()
            page.fill("#key", "demo-pass")
            page.click("#join button:not([type])")
            page.click("#stop")
            page.get_by_text("Cancelled.").wait_for()
            page.locator("#nearby button").first.click()
            page.fill("#key", "demo-pass")
            page.click("#join button:not([type])")
            page.get_by_text("Internet connected · Garden Studio").wait_for()
            page.click("#lab summary")
            page.click('[data-scenario="wired"]')
            page.get_by_text("Internet connected · Internet cable").wait_for()
            page.goto(root + "/home.html")
            page.click("#connect")
            page.locator("[data-camera]").first.click()
            page.locator("#camera-views").wait_for()
            page.goto(root + "/index.html")
            page.get_by_text("VPN protection active").wait_for()
            assert not errors, errors
            print("Simulation passed")
            browser.close()
    finally:
        app.terminate()
