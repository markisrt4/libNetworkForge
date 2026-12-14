"use strict";

// Transport adapter: the presentation does not know API paths or HTTP options.
function createInternetApi(request, prefix = "/api/v1/internet/") {
    if (!/^\/(?:[a-zA-Z0-9_-]+\/)+$/.test(prefix)) throw new TypeError("Invalid API prefix");
    return {
        execute(action, args = {}, signal) {
            if (!["status","scan","connect","cancel","disconnect","forget"].includes(action)) {
                throw new TypeError("Invalid action");
            }
            const timeout = AbortSignal.timeout(6000);
            const read = action === "status";
            return request(prefix + action, {
                method: read ? "GET" : "POST", cache: "no-store", redirect: "error",
                mode: "same-origin", credentials: "same-origin",
                headers: {"X-Impact-Request":"1", "Content-Type":"application/json"},
                body: read ? undefined : JSON.stringify(args), signal: signal ? AbortSignal.any([timeout, signal]) : timeout
            });
        }
    };
}

if (location.protocol === "https:") {
    startInternet(createNetworkForgeClient(fetch).internet);
}
