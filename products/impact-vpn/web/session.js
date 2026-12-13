"use strict";

function startSession(request) {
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
        if (event.detail === 200 || event.detail === 401) {
            showSession(event.detail === 200);
        }
    });

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        password.disabled = true;
        try {
            const response = await request("/api/v1/session", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ password: password.value }),
                redirect: "error",
                credentials: "same-origin",
            });
            if (response.status === 204) {
                window.location.reload();
            } else if (response.status === 429) {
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
            const response = await request("/api/v1/session", {
                method: "DELETE",
                redirect: "error",
                credentials: "same-origin",
            });
            if (response.status !== 204) {
                throw new Error("Sign-out failed");
            }
            window.location.reload();
        } catch {
            feedback.textContent = "Sign-out could not be confirmed. Try again.";
        }
    });
}

if (window.location.protocol === "https:") {
    startSession(fetch);
}
