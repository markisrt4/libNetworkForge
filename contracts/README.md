# NetworkForge application contracts

The OpenAPI 3.1 document describes the existing HTTPS API, not proposed VPN
control endpoints. The current cookie and header names are retained for wire
compatibility. The server also requires the configured exact Origin for
mutations, a trusted HTTPS connection and a direct management LAN peer.

The core library remains independently installable. Shared backend and
simulation modules are source-deployed for now. Impact owns appliance
configuration, static presentation and deployment. The JavaScript internet
adapter is shared; the portal contains a distribution copy checked by tests.
No API compatibility or hardware certification is implied by this extraction.

## Qualification

Install the development-only tools in an isolated environment:

```bash
python -m pip install -r contracts/requirements-validation.txt
bash ci/validate_platform.sh
```

This validates the OpenAPI structure and representative service response schemas,
builds both wheels and verifies imports from an isolated installation. It does
not provision hardware or dispatch hosted CI.

## Version 1 status and cancellation

Clients must tolerate additive fields and treat unknown states as unverified.
Breaking wire changes require a new version and migration period. The v1
request header and cookie names are compatibility identifiers. Authentication
never comes from a JSON property.

A 202 acknowledges the single appliance job. Poll internet/status until idle.
Cancel requests cooperative rollback during connect. Aborting a browser request
does not cancel a server job. Saved networks are returned in the status snapshot.
ConnectionState is spelled `connectionState` on the wire. It summarizes job
progress, association, address and connectivity. An online device may still
report a failed attempt in error after rollback. Only protection reports the
independent VPN policy decision.

The device drops observations after ten seconds. Missing properties mean
unknown. The observed value is device monotonic time and cannot be compared
with a browser clock. Synthetic snapshots carry `simulation: true`. Never use
synthetic protection as evidence for real traffic. The loopback demo adapts
the same service to its sample-only transport without sending password strings.
