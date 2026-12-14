"use strict";

// Transport adapter: the presentation does not know API paths or HTTP options.
function createInternetApi(request, prefix = "/api/v1/internet/") {
    return {
        execute(action, args = {}) {
            const read = action === "status";
            return request(prefix + action, {
                method: read ? "GET" : "POST", cache: "no-store", redirect: "error",
                credentials: "same-origin",
                headers: {"X-Impact-Request":"1", "Content-Type":"application/json"},
                body: read ? undefined : JSON.stringify(args), signal: AbortSignal.timeout(6000)
            });
        }
    };
}

if (location.protocol === "https:") {
    startInternet(createNetworkForgeClient(fetch).internet);
}
