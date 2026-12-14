"use strict";

function startInternet(internet) {
    const el = id => document.getElementById(id);
    const settings = el("settings");
    const feedback = el("internet-feedback");
    const key = el("key");
    let selection, scanned = false, previous = "", mutating = false;
    const polling = createRefreshController(() => send("status"), settings ? 2500 : 5000);
    const errors = {
        cancelled: "Cancelled.",
        timeout: "This took too long. Move closer and try again.",
        credentials_needed: "Check the Wi-Fi password and try again.",
        invalid_request: "Check the Wi-Fi name and password or refresh networks.",
        busy: "Please wait for the current step to finish.",
        not_found: "We can’t find that network. Refresh and try again.",
        unavailable: "Wi-Fi is unavailable. Check your device and try again."
    };

    function reset() {
        key.value = "";
        key.type = "password";
        key.disabled = true;
        el("reveal").textContent = "Show password";
        el("join").hidden = true;
        selection = null;
    }

    function mode() {
        const open = (selection?.security || el("mode").value) === "open";
        key.value = "";
        key.disabled = open;
        key.required = !open;
        key.minLength = (selection?.security || el("mode").value) === "sae" ? 1 : 8;
        el("secret").hidden = open;
        el("disclosure").hidden = !open;
    }

    function choose(item) {
        reset();
        selection = item;
        el("custom").hidden = !!item;
        el("network").required = !item;
        el("selected").textContent = item?.name || "Hidden network";
        el("join").hidden = false;
        mode();
        (item ? key.disabled ? el("join").querySelector("button:not([type])") : key : el("network")).focus();
    }

    function button(parent, label, click) {
        const node = document.createElement("button");
        node.textContent = label;
        node.onclick = click;
        el(parent).append(node);
        return node;
    }

    function render(data) {
        const active = data.saved?.[data.active];
        const name = data.cable ? "Internet cable" : data.cable === false ? active : "";
        feedback.textContent = data.portal && data.cable !== true && data.internet !== true
            ? "You're connected to Wi-Fi. Sign in to get internet access."
            : data.internet === true ? "Internet connected" + (name ? " · " + name : "")
            : data.internet === false ? "No internet connection" : "Internet connection not verified";
        if (!settings) return;
        settings.hidden = false;
        const busy = data.phase !== "idle";
        el("progress").textContent = busy ? ({scan:"Looking for networks…", connect:"Connecting…"}[data.phase] || "Please wait…")
            : data.error ? errors[data.error] || "Unable to connect. Please try again."
            : active ? "Connected to " + active : data.networks.length ? "Choose a network." : "No networks found. Try refreshing.";
        el("stop").hidden = data.phase !== "connect";
        el("disconnect").hidden = !active || busy;
        el("manual").disabled = el("refresh").disabled = busy;
        const signature = JSON.stringify([data.networks, data.saved, active, busy]);
        if (signature === previous) return;
        previous = signature;
        el("nearby").replaceChildren();
        for (const item of data.networks) {
            const row = button("nearby", (item.security === "open" ? "" : "🔒 ") + item.name, () => choose(item));
            const detail = document.createElement("small");
            const signal = item.signal >= 70 ? "Strong" : item.signal >= 40 ? "Good" : "Weak";
            detail.textContent = signal + " signal · " + ({open:"Open",sae:"WPA3", "wpa-psk":"WPA2"}[item.security] || "Not supported");
            row.disabled = busy || item.security === "unsupported";
            row.append(detail);
        }
        el("saved").replaceChildren();
        for (const [saved, label] of Object.entries(data.saved || {})) {
            const connected = data.active === saved;
            button("saved", (connected ? "✓ Connected · " : "Connect · ") + label,
                () => send("connect", {saved})).disabled = connected || busy;
            button("saved", "Forget " + label, () => {
                if (confirm("Forget " + label + "?")) send("forget", {saved});
            }).disabled = busy;
        }
        if (!el("saved").childElementCount) el("saved").textContent = "No saved networks yet.";
    }

    async function send(action, args = {}) {
        const read = action === "status";
        if (mutating) return;
        const id = polling.begin();
        mutating = !read;
        if (!read) {
            reset();
            el("progress").textContent = action === "connect" ? "Connecting…" : "Please wait…";
        }
        try {
            const result = await (read ? internet.getStatus() : internet[action](args));
            if (!polling.current(id)) return;
            if (settings && ["success", "unauthenticated"].includes(result.kind)) {
                document.dispatchEvent(new CustomEvent("impact-session-status", {detail:result.kind === "success"}));
            }
            if (result.kind === "unauthenticated") {
                if (settings) {
                    reset();
                    settings.hidden = true;
                    scanned = false;
                    previous = "";
                    el("nearby").replaceChildren();
                    el("saved").replaceChildren();
                }
                feedback.textContent = "Sign in to check your internet connection.";
                return;
            }
            if (result.kind !== "success") throw new Error(result.error || result.kind);
            const data = result.data;
            if (!read) {
                mutating = false;
                return send("status");
            }
            render(data);
            if (settings && !scanned && data.phase === "idle") {
                scanned = true;
                return send("scan");
            }
        } catch (error) {
            if (!polling.current(id)) return;
            feedback.textContent = errors[error.message] || "Could not reach your device. Please try again.";
            if (settings) reset();
        } finally {
            if (polling.current(id)) {
                mutating = false;
                polling.complete(id);
            }
        }
    }

    if (settings) {
        el("refresh").onclick = () => send("scan");
        el("manual").onclick = () => choose(null);
        el("mode").onchange = mode;
        el("close").onclick = reset;
        el("stop").onclick = () => send("cancel");
        el("disconnect").onclick = () => send("disconnect");
        el("reveal").onclick = () => {
            key.type = key.type === "password" ? "text" : "password";
            el("reveal").textContent = key.type === "password" ? "Show password" : "Hide password";
        };
        el("join").onsubmit = event => {
            event.preventDefault();
            const target = selection ? {id:selection.id} : {name:el("network").value,mode:el("mode").value};
            send("connect", {...target, password:key.value});
        };
        addEventListener("pagehide", reset);
    }
    addEventListener("pagehide", () => polling.stop());
    addEventListener("pageshow", event => { if (event.persisted) location.reload(); });
    send("status");
}


