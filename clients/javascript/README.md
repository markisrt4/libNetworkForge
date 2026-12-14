# NetworkForge browser client

Load networkforge-client.js and compose createNetworkForgeClient with a
request transport. Views receive internet, session or status services and
consume success, unauthenticated, rate_limited or failure results.
Transport failures return a sanitized failure result. Production uses fetch over HTTPS. The demo uses
a synthetic transport that never forwards real passwords.

The product distribution copy is checked byte-for-byte in regression tests.
The legacy internet-api adapter remains for compatibility, but new views
should use the semantic client. Polling and consumer-facing messages remain
presentation responsibilities. Wire security names and saved identifiers
are preserved until a versioned contract migration.

Use a root-relative prefix. Requests use same-origin mode and a six-second
timeout. On a trusted HTTPS page after sign-in, use the following pattern.

```js
const api = createNetworkForgeClient(fetch);
const controller = new AbortController();
const result = await api.internet.getStatus(controller.signal);
if (result.kind === "success") {
    const saved = result.data.saved ?? {};
    // Render names with textContent. Never infer protection from association.
}
```

Use internet.cancel() to request rollback of a pending join. Clear password
fields immediately after submitting. Never persist request bodies.
