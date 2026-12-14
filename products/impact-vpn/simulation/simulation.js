"use strict";
(() => {
    const signedIn = () => Number(sessionStorage.getItem("demoExpiry")) > Date.now();

    async function device(action, payload = {}) {
        return fetch("/simulation", {
            method: "POST", redirect: "error",
            headers: {"Content-Type":"application/json", "X-Impact-Simulation":"1"},
            body: JSON.stringify({action, ...payload}),
            signal: AbortSignal.timeout(5000)
        });
    }

    // Only the browser sees the input. The fake radio receives a sample outcome.
    async function request(path, options) {
        const data = options.body ? JSON.parse(options.body) : {};
        if (path === "/api/v1/session") {
            if (options.method === "DELETE") sessionStorage.removeItem("demoExpiry");
            else if (data.password === "demo-pass") sessionStorage.setItem("demoExpiry", String(Date.now()+900000));
            else return new Response(null, {status:401});
            return new Response(null, {status:204});
        }
        if (!signedIn() && document.getElementById("admin-session")) return new Response(null, {status:401});
        if ("password" in data) {
            data.sample = !data.password ? "open" : data.password === "demo-pass" ? "correct" : "wrong";
            delete data.password;
        }
        return device(path.split("/").pop(), data);
    }

    function scenario(value) {
        return device("scenario", {value});
    }

    document.addEventListener("DOMContentLoaded", () => {
        for (const button of document.querySelectorAll("[data-scenario]")) {
            button.onclick = async () => {
                await scenario(button.dataset.scenario);
                document.getElementById("lab").open = false;
                if (button.dataset.scenario === "off") location.reload();
            };
        }
        if (document.getElementById("admin-session")) {
            const hint = document.createElement("p");
            hint.textContent = "Simulation only. Use demo-pass for sign-in and secured Wi-Fi. Never use real passwords.";
            document.getElementById("admin-session").prepend(hint);
            document.getElementById("admin-password").autocomplete = "off";
            startSession(createNetworkForgeClient(request).session);
        }
        if (typeof startInternet === "function") startInternet(createNetworkForgeClient(request).internet);
        if (typeof refreshStatus === "function") refreshStatus(createNetworkForgeClient(request).status);
        const hero = document.querySelector("#global-hero, #hero");
        if (hero) {
            new MutationObserver(() => scenario(hero.dataset.state)).observe(hero, {
                attributes:true, attributeFilter:["data-state"]
            });
        }
    });
})();
