"use strict";

const title = document.getElementById("status-title");
const internet = document.getElementById("internet-status");
const detail = document.getElementById("status-detail");
const messages = new Map([
    ["unknown", ["Protection not verified", "Open the setup guide for connection help."]],
    ["offline", ["Internet disconnected", "Check the internet cable or your internet connection."]],
    ["connecting", ["Connecting", "Wait for protection to connect."]],
    ["blocked", ["Internet traffic blocked", "Open the setup guide for connection help."]],
    ["protected", ["VPN protection active", "Your appliance has verified the VPN connection."]],
    ["unprotected", ["VPN protection off", "Internet traffic can bypass the VPN."]],
]);

function render(state, online) {
    const [heading, instruction] = messages.get(state);
    const connection = online === null ? "Internet connection unknown"
        : online ? "Internet connected" : "Internet disconnected";
    for (const [element, value] of [[title, heading], [detail, instruction], [internet, connection]]) {
        if (element.textContent !== value) {
            element.textContent = value;
        }
    }
}

async function refreshStatus(service, polling) {
    if (!polling) {
        polling = createRefreshController(
            () => refreshStatus(service, polling), 4000,
            window.setTimeout.bind(window), window.clearTimeout.bind(window)
        );
        window.addEventListener("pagehide", () => polling.stop());
        window.addEventListener("pageshow", event => {
            if (event.persisted) window.location.reload();
        });
    }
    const id = polling.begin();
    try {
        const result = await service.getStatus();
        if (!polling.current(id)) return;
        if (["success", "unauthenticated"].includes(result.kind)) {
            document.dispatchEvent(new CustomEvent("impact-session-status", {
                detail: result.kind === "success",
            }));
        }
        if (result.kind !== "success") throw new Error("Status unavailable");
        const data = result.data;
        if (data?.simulation === true) {
            title.textContent = "Simulation · No traffic is protected";
            detail.textContent = "This demonstration does not change your connection.";
            internet.textContent = data.internet ? "Simulated internet connected" : "Simulated internet unavailable";
            return;
        }
        if (!data || !messages.has(data.protection)
            || (data.internet !== null && typeof data.internet !== "boolean")
            || (["protected", "connecting", "unprotected"].includes(data.protection)
                && data.internet !== true)
            || (data.protection === "offline" && data.internet !== false)) {
            throw new Error("Invalid status");
        }
        render(data.protection, data.internet);
    } catch {
        if (polling.current(id)) render("unknown", null);
    } finally {
        polling.complete(id);
    }
}

if (window.location.protocol === "https:") {
    refreshStatus(createNetworkForgeClient(fetch).status);
}
