"use strict";

const hero = document.getElementById("hero");
const button = document.getElementById("connect");
const locationPicker = document.getElementById("location");
const heading = document.getElementById("state");
const indicator = document.getElementById("indicator");
const detail = document.getElementById("detail");
let state = "off";
let started = 0;
let timer = null;
const sessionTime = document.getElementById("session-time");
const tunnelState = document.getElementById("tunnel-state");
function tick() {
    if (!sessionTime) return;
    const seconds = Math.floor((performance.now() - started) / 1000);
    sessionTime.textContent = String(Math.floor(seconds / 60)).padStart(2, "0") +
        ":" + String(seconds % 60).padStart(2, "0");
}
function target() {
    return locationPicker ? locationPicker.value : hero.dataset.destination;
}

const cameraButtons = document.querySelectorAll("[data-camera]");
const cameraViews = document.getElementById("camera-views");
const cameraStatus = document.getElementById("camera-status");
const feeds = document.querySelectorAll("[data-feed]");
function closeCameras() {
    if (cameraViews) cameraViews.hidden = true;
    feeds.forEach(feed => { feed.hidden = true; });
}
cameraButtons.forEach(control => {
    control.addEventListener("click", () => {
        if (state !== "on" || !cameraViews) return;
        cameraViews.hidden = false;
        feeds.forEach(feed => {
            feed.hidden = control.dataset.camera !== "all" &&
                control.dataset.camera !== feed.dataset.feed;
        });
    });
});
document.getElementById("close-cameras")?.addEventListener("click", closeCameras);
function render(next) {
    cameraButtons.forEach(control => { control.disabled = next !== "on"; });
    if (cameraStatus) cameraStatus.textContent = next === "on" ?
        "Home demo connected. Select a camera." : "Connect to your home demo to view cameras.";
    if (next !== "on") closeCameras();
    state = next;
    if (timer !== null) window.clearInterval(timer);
    timer = null;
    if (tunnelState) tunnelState.textContent = next === "on" ? "Simulated active" : "Inactive";
    if (sessionTime) sessionTime.textContent = "00:00";
    if (next === "on" && sessionTime) {
        started = performance.now();
        timer = window.setInterval(tick, 1000);
    }
    hero.dataset.state = next;
    const map = hero.querySelector(".destination-map");
    const metrics = hero.querySelector(".connection-metrics");
    if (map) map.hidden = next === "off";
    if (metrics) metrics.hidden = next !== "on";
    button.disabled = next === "connecting";
    if (locationPicker) locationPicker.disabled = next !== "off";
    if (next === "on") {
        heading.textContent = "You're connected";
        indicator.textContent = "● SIMULATED PROTECTION ACTIVE";
        detail.textContent = target() + " · Demo connection";
        button.textContent = "Disconnect";
    } else if (next === "connecting") {
        heading.textContent = "Creating your private connection";
        indicator.textContent = "● SIMULATING CONNECTION";
        detail.textContent = "Connecting to " + target();
        button.textContent = "Connecting…";
    } else {
        heading.textContent = "Your privacy starts here";
        indicator.textContent = "● READY TO CONNECT";
        detail.textContent = "Connect to " + target() + " to start your demo session.";
        button.textContent = "Connect";
    }
}

button.addEventListener("click", () => {
    if (state === "on") {
        render("off");
    } else if (state === "off") {
        render("connecting");
        window.setTimeout(() => render("on"), 1100);
    }
});
render("off");
