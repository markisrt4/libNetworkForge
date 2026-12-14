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
        addEventListener() {},
    };
    await runInNewContext(readFileSync(join(__dirname, "../clients/javascript/networkforge-client.js"), "utf8") + "\n" + script, {
        document: { getElementById: (id) => elements.get(id), dispatchEvent() {} },
        CustomEvent: class {},
        window,
        fetch: request,
        AbortController, AbortSignal,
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

test("internet adapter supports injected transport and API prefix", async () => {
    const source = readFileSync(
        join(__dirname, "../products/impact-vpn/web/internet-api.js"), "utf8",
    );
    const context = { location: { protocol: "http:" }, AbortSignal };
    runInNewContext(source, context);
    const calls = [];
    const api = context.createInternetApi(async (path, options) => {
        calls.push({ path, options });
        return { status: 202 };
    }, "/test/internet/");
    await api.execute("status");
    await api.execute("connect", { id: "sample", password: "test-only" });
    assert.equal(calls[0].path, "/test/internet/status");
    assert.equal(calls[0].options.method, "GET");
    assert.equal(calls[0].options.body, undefined);
    assert.equal(calls[1].path, "/test/internet/connect");
    assert.equal(calls[1].options.method, "POST");
    assert.equal(calls[1].options.credentials, "same-origin");
    assert.equal(calls[1].options.headers["X-Impact-Request"], "1");
    assert.equal(JSON.parse(calls[1].options.body).id, "sample");
});

test("semantic services translate authentication and hide HTTP responses", async () => {
    const context = {AbortSignal};
    runInNewContext(readFileSync(join(__dirname, "../clients/javascript/networkforge-client.js"), "utf8"), context);
    const api = context.createNetworkForgeClient(async () => ({status:401}));
    assert.equal((await api.internet.getStatus()).kind, "unauthenticated");
    assert.equal((await api.session.signIn("test")).kind, "unauthenticated");
});

test("refresh controller invalidates old timers and stops on disposal", () => {
    const context = {AbortSignal};
    runInNewContext(readFileSync(join(__dirname, "../clients/javascript/networkforge-client.js"), "utf8"), context);
    const callbacks = [];
    let refreshed = 0;
    const controller = context.createRefreshController(
        () => refreshed++, 100, callback => callbacks.push(callback), () => {}
    );
    const first = controller.begin();
    controller.complete(first);
    const second = controller.begin();
    callbacks[0]();
    assert.equal(refreshed, 0);
    controller.complete(second);
    callbacks[1]();
    assert.equal(refreshed, 1);
    controller.stop();
    callbacks[1]();
    assert.equal(refreshed, 1);
});

test("synthetic protection cannot render as verified", async () => {
    const heading = await display("https:", async () => ({
        status:200, ok:true,
        json:async () => ({protection:"protected", internet:true, simulation:true}),
    }));
    assert.equal(heading, "Simulation · No traffic is protected");
});

test("reject external credentials and sanitize transport failures", async () => {
    const context = {AbortSignal};
    runInNewContext(readFileSync(join(__dirname, "../clients/javascript/networkforge-client.js"), "utf8"), context);
    const request = async (_path, options) => {
        assert.equal(options.mode, "same-origin");
        throw new Error(options.body);
    };
    assert.throws(() => context.createNetworkForgeClient(request, "//example.org/"));
    const client = context.createNetworkForgeClient(request);
    const result = await client.internet.connect({password:"synthetic"});
    assert.equal(result.error, "unavailable");
    assert.equal(JSON.stringify(result).includes("synthetic"), false);
    assert.equal((await client.internet.getStatus(AbortSignal.abort())).error, "cancelled");
});
