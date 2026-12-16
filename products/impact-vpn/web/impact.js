"use strict";
const hero = document.getElementById("global-hero");
const connect = document.getElementById("global-connect");
const quick = document.getElementById("quick-connect");
const rows = Array.from(document.querySelectorAll("[data-server]"));
const search = document.getElementById("server-search");
const points = Array.from(document.querySelectorAll("[data-point]"));
let selected = 0;
let state = "off";
let started = 0;
let pending = null;
function render(next) {
    state = next;
    hero.dataset.state = next;
    hero.hidden = next === "off";
    const row = rows[selected];
    const point = points[selected];
    const x = point.getAttribute("cx");
    const y = point.getAttribute("cy");
    for (const id of ["global-pin", "global-ring"]) {
        const marker = document.getElementById(id);
        marker.setAttribute("cx", x);
        marker.setAttribute("cy", y);
    }
    document.getElementById("global-path").setAttribute("d", "M20 180 Q45 30 " + x + " " + y);
    rows.forEach((item, i) => {
        item.disabled = false;
        item.setAttribute("aria-pressed", String(i === selected));
    });
    quick.disabled = false;
    connect.disabled = false;
    connect.textContent = next === "on" ? "Disconnect" : next === "connecting" ? "Cancel" : "Connect";
    document.getElementById("global-state").textContent = next === "on" ? "You're connected" : next === "connecting" ? "Creating your private connection" : "Ready to connect";
    document.getElementById("global-indicator").textContent = next === "on" ? "● SIMULATED CONNECTION ACTIVE" : next === "connecting" ? "● SIMULATING CONNECTION" : "● READY TO CONNECT";
    document.getElementById("global-detail").textContent = row.dataset.name + " · Demo server";
    document.getElementById("global-latency").textContent = next === "on" ? row.dataset.ping + " ms" : "—";
    document.getElementById("global-time").textContent = "00:00";
    if (next === "on") started = performance.now();
}
function choose(index) {
    if (pending !== null) window.clearTimeout(pending);
    selected = index;
    render("connecting");
    hero.scrollIntoView({ block: "nearest" });
    pending = window.setTimeout(() => { pending = null; render("on"); }, 900);
}
rows.forEach((row, i) => row.addEventListener("click", () => choose(i)));
quick.addEventListener("click", () => choose(rows.reduce((best, row, i) => Number(row.dataset.ping) < Number(rows[best].dataset.ping) ? i : best, 0)));
connect.addEventListener("click", () => {
    if (state === "off") choose(selected);
    else {
        if (pending !== null) window.clearTimeout(pending);
        pending = null;
        render("off");
    }
});
search.addEventListener("input", () => {
    const query = search.value.trim().toLowerCase();
    rows.forEach(row => { row.hidden = !row.dataset.name.toLowerCase().includes(query); });
    document.getElementById("no-servers").hidden = rows.some(row => !row.hidden);
});
window.setInterval(() => {
    if (state !== "on") return;
    const seconds = Math.floor((performance.now() - started) / 1000);
    document.getElementById("global-time").textContent = String(Math.floor(seconds / 60)).padStart(2, "0") + ":" + String(seconds % 60).padStart(2, "0");
}, 1000);
render("off");
