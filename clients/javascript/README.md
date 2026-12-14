# NetworkForge browser client

Load networkforge-client.js and compose createNetworkForgeClient with a
request transport. Views receive internet, session or status services and
consume success, unauthenticated, rate_limited or failure results.
Network failures reject the promise. Production uses fetch; the demo uses
a synthetic transport that never forwards real passwords.

The product distribution copy is checked byte-for-byte in regression tests.
The legacy internet-api adapter remains for compatibility, but new views
should use the semantic client. Polling and consumer-facing messages remain
presentation responsibilities. Wire security names and saved identifiers
are preserved until a versioned contract migration.
