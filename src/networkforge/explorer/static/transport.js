"use strict";
async function webRequest(path, method = "GET", body) {
  const r = await fetch("/api/v1/" + path, {
    method,
    headers: { "X-NetworkForge": "1", "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(16000),
  });
  const data = await r.json();
  if (!r.ok) throw Error(data.error?.message || "Service unavailable.");
  return data;
}

async function explorerRequest(path, method = "GET", body) {
  if (document.documentElement.dataset.desktop !== "true") return webRequest(path, method, body);
  if (!window.pywebview?.api) {
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(Error("Desktop bridge unavailable.")), 10000);
      window.addEventListener("pywebviewready", () => {
        clearTimeout(timer);
        resolve();
      }, { once: true });
    });
  }
  const reply = await window.pywebview.api.request(path, method, JSON.stringify(body ?? null));
  if (!reply.ok) throw Error(reply.error || "Local operation failed.");
  return reply.data;
}
