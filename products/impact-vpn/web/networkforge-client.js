"use strict";

// Semantic services. Only this adapter knows HTTP and wire paths.
function createNetworkForgeClient(request, prefix = "/api/v1/") {
    if (!/^\/(?:[a-zA-Z0-9_-]+\/)+$/.test(prefix)) throw new TypeError("Invalid API prefix");
    async function call(path, method = "GET", payload, signal) {
        const timeout = AbortSignal.timeout(6000);
        try {
            return await receive(await request(prefix + path, {
                method, cache: "no-store", redirect: "error", mode: "same-origin", credentials: "same-origin",
                headers: {"X-Impact-Request":"1", "Content-Type":"application/json"},
                body: payload === undefined ? undefined : JSON.stringify(payload),
                signal: signal ? AbortSignal.any([timeout, signal]) : timeout
            }));
        } catch {
            return {kind:"failure", error: signal?.aborted ? "cancelled" : timeout.aborted ? "timeout" : "unavailable"};
        }
    }
    async function receive(response) {
        if (response.status === 401) return {kind:"unauthenticated"};
        if (response.status === 429) return {kind:"rate_limited"};
        if (response.status === 204) return {kind:"success"};
        if (!response.ok) {
            let error;
            try { error = (await response.json()).error; } catch { /* Empty rejection body. */ }
            return {kind:"failure", error};
        }
        const data = await response.json();
        return {kind:"success", data};
    }
    return {
        internet: {
            getStatus: signal => call("internet/status", "GET", undefined, signal),
            scan: () => call("internet/scan", "POST", {}),
            connect: (target, signal) => call("internet/connect", "POST", target, signal),
            disconnect: () => call("internet/disconnect", "POST", {}),
            forget: (target, signal) => call("internet/forget", "POST", target, signal),
            cancel: () => call("internet/cancel", "POST", {})
        },
        session: {
            signIn: password => call("session", "POST", {password}),
            signOut: () => call("session", "DELETE")
        },
        status: {getStatus: () => call("status")}
    };
}

// Single scheduled refresh, invalidated whenever an explicit operation begins.
function createRefreshController(refresh, interval, schedule = setTimeout, cancel = clearTimeout) {
    let generation = 0, timer, stopped = false;
    return {
        begin() {
            cancel(timer);
            return ++generation;
        },
        current(id) { return !stopped && id === generation; },
        complete(id) {
            if (!this.current(id)) return;
            cancel(timer);
            timer = schedule(() => {
                if (this.current(id)) refresh();
            }, interval);
        },
        stop() {
            stopped = true;
            ++generation;
            cancel(timer);
        }
    };
}
