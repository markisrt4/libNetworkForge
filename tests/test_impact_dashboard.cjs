"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const script = readFileSync(
    join(__dirname, "../products/impact-vpn/web/status.js"), "utf8",
);

async function display(protocol, request) {
    const elements = new Map([
        ["status-title", { textContent: "Protection not verified" }],
        ["internet-status", { textContent: "Internet connection unknown" }],
        ["status-detail", { textContent: "" }],
    ]);
    const window = {
        location: { protocol },
        setTimeout() {},
        clearTimeout() {},
    };
    await runInNewContext(script, {
        document: { getElementById: (id) => elements.get(id), dispatchEvent() {} },
        CustomEvent: class {},
        window,
        fetch: request,
        AbortController,
    });
    return elements.get("status-title").textContent;
}

test("HTTP preview remains usable without requesting the API", async () => {
    let requested = false;
    const status = await display("http:", () => { requested = true; });
    assert.equal(requested, false);
    assert.equal(status, "Protection not verified");
});

test("HTTPS dashboard displays valid protection evidence", async () => {
    const status = await display("https:", async (path, options) => {
        assert.equal(path, "/api/v1/status");
        assert.equal(options.cache, "no-store");
        assert.equal(options.credentials, "same-origin");
        return { ok: true, json: async () => ({ protection: "protected", internet: true }) };
    });
    assert.equal(status, "VPN protection active");
});

test("HTTPS dashboard rejects missing and contradictory status", async () => {
    const malformed = { protection: "protected", internet: false };
    assert.equal(await display("https:", async () => ({
        ok: true,
        json: async () => malformed,
    })), "Protection not verified");
    assert.equal(await display("https:", async () => {
        throw new Error("offline");
    }), "Protection not verified");
});
