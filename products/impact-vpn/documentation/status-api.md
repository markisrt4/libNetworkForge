# Appliance status integration

The HTTP preview remains available offline and has no credential forms. The
HTTPS dashboard polls a same-origin `GET /api/v1/status` endpoint. Its response
contains `protection` and `internet`, with nullable internet availability.
Missing, rejected or malformed responses return the dashboard to unknown.

```mermaid
flowchart LR
    Browser --> Transport[HTTPS and session middleware]
    Transport --> Status[Read-only status contract]
    Status --> Observe[Network and VPN observation adapter]
    Observe --> Runtime[Managed VPN runtime]
```

<div class="forge-diagram-legend">

**Diagram legend**

- Rectangles represent the dashboard and the components that provide appliance status.
- Directed arrows show the request and observation flow from browser to VPN runtime.

</div>

The production service must authenticate requests, restrict administration to
the LAN and return `Cache-Control: no-store`. Its HTTPS and authentication flags
must come from trusted server middleware. Request headers or body fields must
never set these flags. The contract returns 401 for unauthenticated requests,
403 for insecure transport and a redacted 503 when observation fails. Keep
configuration changes on separate endpoints subject to session and CSRF checks.

Capture WAN availability, live tunnel verification, firewall enforcement and
the current traffic block or bypass decision in one observation. Use a
monotonic timestamp from the same clock as the API. An observation expires
after ten seconds. The policy reports state and cannot apply traffic rules.

## Branch dependencies

The inspected product revision is `85f1552`. The managed VPN runtime is on
`feature/vpn-support` at `baa69ff`. It has client lifecycle, firewall, policy
routing, route verification, DHCP, hotspot and supervisor components that the
product should reuse. Map verified runtime evidence to the status contract
after approving upstream integration. Confirm the production composition and
test IPv4, IPv6 and DNS leak prevention before exposing an activation action.

`feature/vpn-clients` at `f0b138e` adds managed OpenVPN client components.
Keep provider enrollment behind a product workflow and reuse the managed
client lifecycle for transport. The connector returned 404 for
`feature/vpn-server`. The support branch comparison already exposes server
components. Local server deployment is outside initial appliance enrollment.

The [local administration service](local-administration.md) provides local
enrollment and origin-checked, rate-limited sign-in and sign-out. Trusted
HTTPS deployment, transactional provisioning, service installation and
physical recovery still need qualification. Use an isolated deployment test with mock adapters before
physical acceptance. A production deployment must retain local management
during WAN and VPN failures and must avoid introducing a second DHCP server
on the NetworkManager-managed LAN.

The WSGI adapter uses the direct `REMOTE_ADDR`, server-set
`wsgi.url_scheme`, and authenticated `REMOTE_USER` values and ignores
client-supplied forwarding or identity headers. Deploy it behind middleware
that sets these values from authenticated transport and a validated session.
Bind the production listener to the LAN and enforce ingress restrictions on
the LAN interface as well. Address filtering alone does not prove ingress.
