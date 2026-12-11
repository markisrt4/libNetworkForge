"use strict";

const hero = document.getElementById("hero");
const button = document.getElementById("connect");
const locationPicker = document.getElementById("location");
const heading = document.getElementById("state");
const indicator = document.getElementById("indicator");
const detail = document.getElementById("detail");
const destination = document.getElementById("destination");
const regionPanel = document.getElementById("region-panel");
const destinationDetail = document.getElementById("destination-detail");
const descriptions = {
    impact: "Browse through Impact VPN servers.",
    home: "Access your home network while traveling.",
    work: "Access your organization's approved VPN."
};
let state = "off";

function target() {
    if (destination.value === "home") return "My Home";
    if (destination.value === "work") return "My Work";
    return locationPicker.value;
}
function updateDestination() {
    regionPanel.hidden = destination.value !== "impact";
    destinationDetail.textContent = descriptions[destination.value];
}
destination.addEventListener("change", updateDestination);
updateDestination();

function render(next) {
    state = next;
    hero.dataset.state = next;
    button.disabled = next === "connecting";
    locationPicker.disabled = next !== "off";
    destination.disabled = next !== "off";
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
        detail.textContent = "Choose your destination and connect in one tap.";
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
