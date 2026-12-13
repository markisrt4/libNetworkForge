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

async function refreshStatus(request) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 3000);
    try {
        const response = await request("/api/v1/status", {
            cache: "no-store",
            credentials: "same-origin",
            redirect: "error",
            signal: controller.signal,
        });
        document.dispatchEvent(new CustomEvent("impact-session-status", {
            detail: response.status,
        }));
        if (!response.ok) {
            throw new Error("Status unavailable");
        }
        const data = await response.json();
        if (!data || !messages.has(data.protection)
            || (data.internet !== null && typeof data.internet !== "boolean")
            || (["protected", "connecting", "unprotected"].includes(data.protection)
                && data.internet !== true)
            || (data.protection === "offline" && data.internet !== false)) {
            throw new Error("Invalid status");
        }
        render(data.protection, data.internet);
    } catch {
        render("unknown", null);
    } finally {
        window.clearTimeout(timeout);
        window.setTimeout(() => refreshStatus(request), 4000);
    }
}

if (window.location.protocol === "https:") {
    refreshStatus(fetch);
}
