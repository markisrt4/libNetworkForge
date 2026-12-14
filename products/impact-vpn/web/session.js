"use strict";

function startSession(session) {
    const section = document.getElementById("admin-session");
    const form = document.getElementById("admin-login");
    const password = document.getElementById("admin-password");
    const logout = document.getElementById("admin-logout");
    const feedback = document.getElementById("admin-feedback");

    function showSession(signedIn) {
        section.hidden = false;
        form.hidden = signedIn;
        password.disabled = signedIn;
        logout.hidden = !signedIn;
    }

    document.addEventListener("impact-session-status", (event) => {
        if (typeof event.detail === "boolean") {
            showSession(event.detail);
        }
    });

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        password.disabled = true;
        try {
            const result = await session.signIn(password.value);
            if (result.kind === "success") {
                window.location.reload();
            } else if (result.kind === "rate_limited") {
                feedback.textContent = "Too many attempts. Wait one minute and try again.";
            } else {
                feedback.textContent = "Sign-in failed. Check your password and try again.";
            }
        } catch {
            feedback.textContent = "Could not reach the appliance. Try again.";
        } finally {
            password.value = "";
            password.disabled = false;
        }
    });

    logout.addEventListener("click", async () => {
        try {
            const result = await session.signOut();
            if (result.kind !== "success") {
                throw new Error("Sign-out failed");
            }
            window.location.reload();
        } catch {
            feedback.textContent = "Sign-out could not be confirmed. Try again.";
        }
    });
}

if (window.location.protocol === "https:") {
    startSession(createNetworkForgeClient(fetch).session);
}
