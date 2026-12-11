"use strict";

const hero = document.getElementById("hero");
const button = document.getElementById("connect");
const locationPicker = document.getElementById("location");
const heading = document.getElementById("state");
const indicator = document.getElementById("indicator");
const detail = document.getElementById("detail");
let state = "off";

function render(next) {
    state = next;
    hero.dataset.state = next;
    button.disabled = next === "connecting";
    locationPicker.disabled = next !== "off";
    if (next === "on") {
        heading.textContent = "You're connected";
        indicator.textContent = "● SIMULATED PROTECTION ACTIVE";
        detail.textContent = locationPicker.value + " · Demo connection";
        button.textContent = "Disconnect";
    } else if (next === "connecting") {
        heading.textContent = "Creating your private connection";
        indicator.textContent = "● SIMULATING CONNECTION";
        detail.textContent = "Connecting to " + locationPicker.value;
        button.textContent = "Connecting…";
    } else {
        heading.textContent = "Your privacy starts here";
        indicator.textContent = "● READY TO CONNECT";
        detail.textContent = "Choose a VPN location and connect in one tap.";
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
