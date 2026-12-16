# NetworkForge Explorer

Explorer is a single-operator, in-memory viewer. FastAPI provides typed JSON
validation and OpenAPI. Uvicorn serves the API and native HTML, CSS, JavaScript
and SVG from one origin. All assets ship in the package. No Node runtime,
telemetry, internet connection or background polling daemon is required.

## Debian 13 installation

Start in a clean checkout with no pending merge. Install Python tooling if
needed, using an account authorized for host package changes.

```bash
git fetch origin
git switch feature/network-discovery
git pull --ff-only
sudo apt-get install -y python3-venv
bash scripts/provision_discovery.sh --check
```

A check exits 1 for missing tools. Review the installer before explicitly
running it with package installation rights. Return to a normal user for
application setup and launch.

```bash
sudo bash scripts/provision_discovery.sh --install
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[web]'
networkforge-discover serve --host 127.0.0.1 --port 8080 --open-browser
```

Open <http://127.0.0.1:8080> with the exact numeric host. Omit --open-browser
on headless systems. Stop with Ctrl+C. In another terminal verify readiness
and the machine-readable contract without running active probes.

```bash
curl -fsS http://127.0.0.1:8080/api/v1/health
curl -fsS http://127.0.0.1:8080/openapi.json | python3 -m json.tool
```

The host script accepts no arguments (check), --check or --install. On Debian
and Ubuntu it installs missing iproute2, iputils-ping, dnsutils and nmap.
Termux uses pkg and checks Android ping. No sudo runs inside the script.
See [host setup](discovery.md#host-setup) for Forge integration. Restricted
netlink or missing native Python wheels may limit Android support.

## Working with Explorer

Overview shows the latest snapshot. The refresh button rereads observations
and retained history. Settings are browser-local, with manual refresh at zero
and a minimum ten seconds otherwise. Refresh pauses in background tabs and
while editing. Devices lists historical results. Use the column headings to
sort, search across metadata and switch scans with the result selector.
Unknown means no reliable identification. Unavailable denotes missing
observations or capabilities. Timestamps use browser local time in the UI
and UTC in JSON. Topology groups IP assignments and inferred relationships.
It does not report physical wiring or prove current device availability.

By default no subnet is approved and no external echo target is configured.
For an authorized LAN, set the following variables to the exact private
network and an approved external numeric IPv4 destination. Both are optional.

```bash
read -r -p 'Approved local CIDR: ' LAN
read -r -p 'Approved external echo IPv4: ' TARGET
networkforge-discover serve --allow-subnet "$LAN" --internet "$TARGET"
```

Repeat --allow-subnet for additional authorized networks. Only canonical
RFC1918 ranges within --max-addresses (1–256, default 256) on exactly one
active supported link qualify. The backend checks the link again at execution.
A narrow approved slice of a larger connected network is permitted. The
browser must explicitly authorize each request. No raw Nmap options or
ports are accepted. Only enable reverse DNS or mDNS if disclosing addresses
to the resolver or local peers is acceptable. Avahi is optional.

Run diagnostics explicitly. This queries configured resolvers for the fixed
--hostname (default example.com), tests gateways and optionally pings the
operator-selected --internet destination. Use a genuine external address.
An unanswered echo can mean filtering. Treat it as inconclusive. The browser
shows the most recent diagnostic in this tab. Results reflect test time.

## Architecture

```text
Browser or local client
        |
  Host, TLS, authentication, origin and request limits
        |
  FastAPI v1 -------- local packaged assets
    |          |
    |       bounded jobs ---- cancellation and expiry
    |          |             |
  snapshot   diagnose       scan
    |          |             |
  ip/sysfs   ping/dig       Nmap and optional resolution

Settings GUI ---- discovery.address_summary ---- snapshot
```

The [core library](discovery.md) imports no server dependencies. The launcher
loads Explorer only for serve. One event loop owns job transitions. Blocking
reads and diagnostics run off-loop. Snapshot requests share a two-second
cache and twelve-second inspection deadline. The server starts no scans.
Job deadlines include queue time. Cancellation terminates asynchronous scan
and name processes. A running synchronous command finishes within its own
timeout before its worker exits. The stop signal prevents subsequent probes.
Shutdown cancels jobs, drains managed workers and clears memory.

## API v1

Read the exact field schemas at `/openapi.json`. All paths below use
`/api/v1`. No endpoint accepts query parameters. POST takes a JSON object.
Send `X-NetworkForge: 1` on POST and DELETE. GET never starts an active probe.

| Method | Path | Result |
| --- | --- | --- |
| GET | /health | Service readiness |
| GET | /network/status | Snapshot, settings summary, VPN names and eligible ranges |
| GET | /network/interfaces | Link records |
| GET | /network/addresses | IPv4 assignments |
| GET | /network/routes | Routes, defaults and policy rules |
| GET | /network/gateways | Default gateway addresses |
| GET | /network/dns | Configured and visible upstream servers |
| GET | /network/neighbors | Kernel cache entries |
| GET | /network/connectivity | Address summary with latest retained diagnostic evidence |
| GET | /network/subnets | Approved local CIDRs and interfaces |
| POST | /network/diagnostics | Queue fixed-policy checks |
| GET, DELETE | /network/diagnostics/{id} | Read or cancel a diagnostic |
| GET, POST | /discovery | List newest first or queue a discovery |
| GET, DELETE | /discovery/{id} | Read or cancel a discovery |

POST returns 202 with a job. Poll the corresponding GET path using its
32-character hexadecimal id. DELETE cancels pending work and returns the
record. Completed records remain until expiration or eviction. State is
queued, running, completed, failed, cancelled or timed_out. Inspect created_at,
finished_at, error and result. A completed job can contain failed individual
probes, missing identifiers or partial observations. Interrupted scans never
publish incomplete XML as a successful result.

| Request | Fields |
| --- | --- |
| Both | timeout in seconds, 1–120, default 30 |
| Diagnostics | retries 0–4, probe_timeout 1–10 seconds, defaults 0 and 3 |
| Discovery | cidr string, authorized true, optional reverse_dns and mdns (false), manufacturer (true), retention 1–3600 seconds (600) |

All operation inputs use strict types and reject extra fields. Errors have
the form `{"error":{"status":403,"message":"..."}}`. Check host (400),
authentication (401), authorization and origin (403), expired IDs (404),
changed links (409), size (413), JSON media type (415), validation (422),
capacity (429), local failures (500) and inspection timeout (504).

## Security and deployment

Loopback trusts local OS users. Bind to a specific IPv4 only. Never expose
the default unauthenticated listener through forwarding. Remote launch
requires --remote, a trusted certificate with a matching IP subject alternative
name, its private key and a random ASCII password of at least 24 characters.
Use a restricted management network. The HTTP Basic username is explorer.
Use a secret manager or a protected interactive prompt. Avoid shell tracing.

```bash
read -r -p 'Management IPv4: ' BIND
read -r -s -p 'Explorer password: ' NETWORKFORGE_PASSWORD
export NETWORKFORGE_PASSWORD
networkforge-discover serve --remote --host "$BIND" --port 8443 \
  --cert /etc/networkforge/server.crt --key /etc/networkforge/server.key
unset NETWORKFORGE_PASSWORD
```

Use HTTPS directly. Forwarded headers are disabled. Host and browser origin
must match the configured listener. Cross-origin requests are restricted,
CORS is disabled and a custom header protects mutations. The CSP disallows
external scripts, embedded frames and inline handlers. Device strings are
escaped. No access logs, credentials in URLs or persistent inventory stores
are needed. Treat every local user or authenticated client as able to read
the shared history and operate approved jobs. No multi-user isolation.

The single process admits 240 requests and 12 starts per rolling minute,
fixed bodies up to 4096 bytes, 32 concurrent connections/tasks at the server,
--workers 1–8 (default 2), --capacity up to 64 records (default 16) and
--retention up to 3600 seconds (default 900). Shorter requested retention
wins. Capacity pressure evicts terminal records first. Closing the browser
does not cancel a job. No automatic firewall or privilege changes occur.

The optional [systemd example](../deploy/networkforge-explorer.service)
expects a non-editable web installation under /opt/networkforge, readable by
a dynamic user. It sets no capabilities and listens only on loopback.
Review paths and permissions before deployment. Ping and ARP may be
restricted by hardening. Nothing installs or starts this unit automatically.

## Validation and troubleshooting

Run from the repository after the branch synchronization above.

```bash
bash ci/setup_quality_env.sh
source .venv-quality/bin/activate
python ci/quality_gate.py
bash ci/check_explorer_package.sh
```

The offline package check requires provisioned build and web dependencies.
The browser regression uses optional Playwright with an installed chromium
executable. It intercepts requests with a synthetic ASGI test client.
If tools are missing, check the host script first. For empty subnet lists,
check the launch allowlist, link state, CIDR and overlapping assignments.
For 403 errors check the numeric origin and explicit approval. For 429
responses wait before retrying. For stale history check the server retention
limit. For restricted devices validate inspection and tool permissions before
enabling optional operations. Do not run the server as root to fix missing data.
