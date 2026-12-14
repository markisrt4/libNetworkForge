# Impact internet management on Debian Bookworm

See the separate [customer guide](get-online.md). This is a hardware acceptance candidate. Keep the HTTP demonstration and dedicated management radio operational throughout testing.

## Architecture and trust

```mermaid
flowchart LR
    Browser --> TLS[Nginx on management LAN]
    TLS --> Web[Unprivileged session application]
    Web --> Broker[Private radio service]
    Broker --> NM[NetworkManager system bus]
    NM --> Radio[Upstream radio]
    Broker --> Policy[Existing routes and firewall]
```

<div class="forge-diagram-legend">

**Diagram legend**

- Rectangles identify the appliance components and the client.
- Arrows show request flow and the system services used by the broker.

</div>

Nginx serves a separate HTTPS origin on the prototype LAN address. Its fixed header allowlist discards client transport assertions. Only this TLS virtual host may reach the Gunicorn socket. The server supplies the direct peer address. Never expose backend.wsgi over TCP or use a shared proxy account with untrusted apps. One worker maintains the existing 15-minute sessions and login limit. The web service has a private network namespace, no system bus and no sudo. It can only request the radio operations below. A compromise of this account could exercise those operations. Keep the appliance dedicated.

The local root broker uses Debian python3-dbus and the system bus. The web process cannot open NetworkManager profiles. The broker runs with a read-only system except its private runtime, state, scratch and lifecycle lock directory. Protect the checkout and deployment inputs from other writers. Approval of this service is approval of the small privileged broker and its imported Python code. Use normal logging levels, no request-body logging, D-Bus tracing or core dumps.

The library checks ethtool permanent addresses independently of randomized scan addresses, distinct sysfs PHY paths, the configured AP UUID on its expected interface and the current upstream owner. The [radio management guide](../../../docs/radio-management.md) describes rebinding and interrupted trial recovery. Legacy profiles require stable interface naming. Drivers without permanent addresses or independent PHY information fail closed. Do not alias radios or share the upstream interface with another manager. Unknown active profiles block operations. Management AP configuration, firewall, DHCP and DNS services are outside the mutation API.

The browser presentation in `internet.js` accepts an injected internet adapter.
`internet-api.js` owns HTTP routes, headers and serialization; the simulator
provides its own request transport. No radio interfaces or socket addresses
belong in the presentation.

## Session and radio API

Use the existing [session protocol](local-administration.md) over trusted HTTPS. All radio paths start with `/api/v1/internet/`. Send the session cookie and `X-Impact-Request: 1` on every call. POST also requires the exact configured Origin and JSON object of at most 2048 bytes with string values. No CORS. SameSite Strict, a non-simple header and exact origin checks prevent cross-site mutations. There are 120 radio calls per minute per worker. Sign out with DELETE on `/api/v1/session`.

| Method and suffix | Body | Result |
| --- | --- | --- |
| GET status | none | Progress, nearby choices, saved UUID map and observations |
| POST scan | {} | Rescan the authorized radio |
| POST connect | id, password | Use a random scan handle valid for three minutes |
| POST connect | name, mode, password | Hidden network, mode open, wpa-psk or sae |
| POST connect | saved | Activate a managed UUID |
| POST cancel | {} | Request cancellation of current join |
| POST disconnect | {} | Deactivate current managed UUID |
| POST forget | saved | Disconnect if necessary and delete managed UUID |

Use an empty password for open networks. Names must be printable UTF-8, 1–32 bytes. WPA2 Personal takes 8–63 bytes and SAE takes 1–63. Raw PSKs, enterprise, WEP, unsupported modes and binary names aren't offered. Mixed WPA2/WPA3 uses SAE only. The client never chooses the security of a scanned entry.

A 202 acknowledges a job. Poll status for phase idle, scan, connect, disconnect or forget. An empty error denotes no recorded failure. Errors include cancelled, credentials_needed, address_failed, not_found, timeout, unable_to_connect and unavailable. A missing secret alone doesn't prove a wrong password. Request failures include 400 invalid_request, 401 session required, 403 forbidden, 409 busy, 413 invalid_size, 429 slow_down and 503 unavailable. Reauthenticate after service restart. The single job is shared across administrators.

Networks contain id, name, signal (0–100) and security. Saved maps UUID to name. Active identifies a managed profile. Snapshot fields local, upstream, associated, address, route, cable, dns, internet, portal and vpn are optional booleans. Omission means unknown. Local means the device reports the management link up. Test client DHCP and DNS separately. Address means Wi-Fi IPv4. Route and cable describe the main IPv4 default, which policy routing can override. An optional vpn_uuid indicates a NetworkManager connection only. The [status policy](status-api.md) independently evaluates protection. This installer provides no tunnel and firewall verifier, so it cannot assert protection. Observations expire after ten seconds.

## Activation, persistence and connectivity

The Radio protocol separates activate, state, finish and rollback. Each mutation holds the KeyfileStore lifecycle lock. A trial uses AddConnectionUnsaved with a generated UUID, permanent MAC, infrastructure mode, explicit activation device and autoconnect off. Credentials travel in the HTTPS body, private socket and system bus. They are absent from argv, the ownership registry and responses. Python cannot guarantee immediate memory erasure. NetworkManager stores successful system secrets on disk. Protect the appliance and backups accordingly.

Activation polls device state for up to 45 seconds plus bounded backend calls and cleanup. Successful activation commits with autoconnect enabled. Cancel, timeout or failure attempts to delete the trial and reactivate the previous authorized UUID. Restoration is asynchronous. Removal of hardware, service interruption or lost bus replies can prevent cleanup. Inspect inactive trials before retrying. The root-only registry in /var/lib/impact-radio binds the UUID to name and security. Preserve it across upgrades. Multiple successful new joins can create separate saved profiles. Forget each unwanted entry. A disconnect permits another authorized network to autoconnect.

Keep an auto-connecting wired profile with IPv4 metric 100 and Wi-Fi at 600. Carrier loss removes the wired route. With fresh sampling of NetworkManager's cached per-device connectivity, 15 seconds of limited, portal or absent wired connectivity plus full wireless connectivity selects transient Wi-Fi metric 50. Recovery restores 600 after stabilization. Only the UUID-checked applied Wi-Fi connection changes via versioned Reapply. IPv6 retains normal automatic route preference. With connectivity checking disabled or inconclusive, failover for a cable with link but no service is not guaranteed. The broker does not enable NetworkManager probes. Review any existing probe configuration against VPN and DNS policies.

Optionally set probe to an operator-controlled HTTPS URL returning exactly 204. The broker uses the regular resolver and routing table, verifies TLS, follows no redirects, and supplies no bypass rule or interface binding. Verify the appliance's own traffic is covered by the required kill switch before enabling it. Failure or blocking leaves internet unknown. No uplink and no default route means offline. Internet verification is independent of the passive per-device portal hint. When NetworkManager reports a portal the UI can prompt for venue sign-in. No redirect URL is trusted. Venue authentication and any future validated portal handoff belong behind explicit policy checks. Do not intercept DNS or bypass fail-closed rules.

## Prepare and validate

From the repository root, with a clean worktree and the implementation commits available on the approved branch, run the following in Bash. When importing a local bundle first, preserve the local commits and check that the remote is an ancestor before pulling.

```bash
set -e
if git rev-parse -q --verify MERGE_HEAD; then git status; exit 1; fi
test -z "$(git status --porcelain)"
git fetch origin
git switch feature/impact-wifi-setup
git pull --ff-only
git log -1 --oneline
source .venv-quality/bin/activate
forge-ci check
forge-ci types
forge-ci docs
forge-ci size
forge-ci test -- --junitxml="${TMPDIR:-/tmp}/impact-results.xml"
forge-ci build
bash ci/test_impact_vpn.sh smoke
```

Use the provisioned Forge CI environment. If absent on a connected development host, use `bash ci/setup_quality_env.sh` first. Optional mobile regression with Playwright and /usr/bin/chromium uses `python tests/impact_mobile.py`. All requests are mocked.

## Renegade installation

Use a console and a reviewed existing Bookworm AP with persistent NetworkManager shared mode, dedicated Nginx and LAN firewall rules for TCP 80 and 443. Verify ingress isolation on **both** upstream ports, including spoofed LAN sources. The Nginx source ACL cannot enforce ingress interface isolation alone. Verify LAN subnet doesn't overlap the upstream. The existing autostart scripts are for initially provisioning a prototype only. An existing functional AP needs no reprovisioning.

Obtain a registered management name and per-appliance private key and full chain from a trusted issuer independently, for example with DNS validation. Do not request a public certificate for impact.vpn. Put the exact name on the setup card. In the existing shared DNS service publish only that name locally, for example `host-record=manage.example.org,192.168.50.1` with your registered name substituted. Provision this before customer use. Keep impact.vpn for the HTTP demo. Verify offline resolution, client trust and clock validity. Never accept certificate warnings. Renew before expiry, validate the chain and key then run `sudo nginx -t && sudo systemctl reload nginx`. Keep the prior valid pair for recovery. Use the console if the clock, DNS or certificate is invalid.

From the repository root on the appliance, after the branch and merge checks above, run the following. Replace the example host and paths. Paths must be absolute and contain only letters, numbers, slash, underscore, dot and hyphen. Use a root-owned 0600 key. Confirm the interface assignments at the console first.

```bash
cd products/impact-vpn
bash deployment/management.sh plan
sudo apt-get install python3-dbus gunicorn network-manager ethtool iw iproute2 nginx curl openssl dnsutils
nmcli -f DEVICE,TYPE,STATE device
nmcli -g ipv4.route-metric connection show "$(nmcli -g GENERAL.CON-UUID device show eth0)"
sudo ethtool -P wlan0
sudo ethtool -P wlan1
sudo install -d -m 0700 /etc/impact
sudo test -f /etc/impact/admin || sudo env PYTHONPATH=../.. python3 -m backend.credentials /etc/impact/admin
sudo python3 - <<'PY'
import json, subprocess
def get(*args):
    return subprocess.check_output(args,text=True).strip()
def permanent(name):
    return get("ethtool","-P",name).split(": ")[1]
settings = dict(adapter=dict(interface="wlan0",mac=permanent("wlan0"),
    lan_interface="wlan1",lan_mac=permanent("wlan1")),
    wired="eth0",lan_uuid=get("nmcli","-g","GENERAL.CON-UUID","device","show","wlan1"),
    probe="")
with open("/etc/impact/radio.json","x") as stream:
    json.dump(settings,stream)
PY
sudoedit /etc/impact/radio.json
HOST=manage.example.org
CERT=/etc/impact/fullchain.pem
KEY=/etc/impact/private.pem
dig @192.168.50.1 "$HOST" +short
sudo env IMPACT_LAN_REVIEWED=yes bash deployment/management.sh install "$HOST" "$CERT" "$KEY"
sudo systemctl is-active impact-radio impact-web nginx NetworkManager
sudo nginx -t
```

The exclusive-create configuration block is for first installation only. Check the detected values against the hardware inventory. Set an approved probe for positive internet verification. Re-run the install command for upgrades. To refresh an existing, standard HTTP prototype separately, use `sudo env IMPACT_LAN_REVIEWED=yes IMPACT_PORTAL_LANDING=demo bash deployment/deploy-portal.sh install`. Custom HTTPS sites must remain separate. The combined prototype provisioner invokes management only when IMPACT_HOST, IMPACT_CERT and IMPACT_KEY are provided. Its earlier AP and HTTP stages are independent of the management transaction.

## Recovery and hardware acceptance

Installation backs up managed files below /var/backups, checks Nginx and service health and rolls back on failure. Save the printed backup path. Review changed checksums before proceeding. To withdraw the HTTPS service while retaining the HTTP site, enrollment, account and saved profiles, from products/impact-vpn run

```bash
sudo env IMPACT_LAN_REVIEWED=yes bash deployment/management.sh remove
sudo nginx -t
curl --noproxy '*' -fsS http://192.168.50.1/ -o /dev/null
```

For a version rollback, remove management and reinstall the last reviewed package with the same external settings and certificate pair. If automatic restoration fails, inspect the printed directory at the console. Restore the backed-up impact-management directory to /opt, both service files to /etc/systemd/system and impact-management.conf to /etc/nginx/conf.d only after checking ownership and preserving the failed version. Run `sudo systemctl daemon-reload && sudo systemctl enable --now impact-radio impact-web && sudo nginx -t && sudo systemctl reload nginx`. Do not remove unrelated profiles or restart NetworkManager. For hardware mismatch, inspect permanent addresses and PHY links and restore the assigned adapter. For unknown internet, check the approved endpoint, DNS, VPN policy and route. Never print secrets for diagnostics.

**Physical acceptance is pending.** Record the revision, kernel, driver, adapter models, result and recovery time at each step. Use test networks and unique disposable credentials. Keep a console attached. From a LAN client run the following continuously through changes, substituting the configured host.

```bash
HOST=manage.example.org
ip -4 address
ip -4 route
dig @192.168.50.1 impact.vpn +short
dig @192.168.50.1 "$HOST" +short
while sleep 2; do
  date -u
  curl --noproxy '*' -fsS --max-time 3 http://impact.vpn/ -o /dev/null || echo HTTP-failed
  curl --noproxy '*' -fsS --max-time 3 "https://$HOST/internet.html" -o /dev/null || echo HTTPS-failed
done
```

On the appliance observe from a second terminal with

```bash
nmcli -f UUID,TYPE,DEVICE connection show --active
ip -4 route show default
sudo systemctl status impact-radio impact-web --no-pager
```

1. Cold boot with no cable or saved upstream. Join Impact VPN, verify DHCP lease, local gateway and both local names, both pages and offline status. Verify neither upstream can open management.
2. Sign in, refresh, join an open test network, then WPA2 and supported SAE. Test a hidden network. Confirm lock, name, association, address, route and independent HTTPS verification. Exercise a venue portal with no bypass.
3. Try a wrong password, cancel another attempt, withhold DHCP and block DNS in the test network. Verify previous profile recovery, honest uncertainty, password clearing and uninterrupted local access.
4. Plug in a working cable. Verify preference, then simulate cable service loss while retaining carrier. Record NM connectivity support and metric changes. Restore service, unplug and verify wireless recovery. Check IPv6 and protected routes separately.
5. Disconnect, reconnect from saved, power cycle and verify reconnection. Remove and reinsert only the upstream USB radio. Verify refusal during absence, local continuity and recovery with stable names. Forget the test network and verify absence after reboot.
6. Inspect process arguments, service logs and browser storage locally for credential leakage without copying sensitive output. Confirm no passwords accepted on HTTP. Check all demo destinations, camera and VPN information. Verify VPN loss cannot yield protected status or leak probes through the kill switch.
7. Repeat install, exercise removal and rollback, then recheck the HTTP demo, AP profile, DNS and DHCP. Record any interruption as a failure. Keep MAR-117 open pending maintainer sign-off.

## Additional Renegade checks

At the local console, from the repository root, record counts and qualified
modes before and after cold boot and USB reinsertion. Keep raw identifiers private.

```bash
sudo env PYTHONPATH=src python3 - <<'PY'
from networkforge.radio_inventory import capabilities, inventory
for index, item in enumerate(inventory()):
    report = capabilities(item.radio)
    print(index, bool(item.permanent), bool(item.serial), item.driver,
          sorted(report.modes), sorted(report.bands), report.limits)
PY
```

Use a spare upstream adapter with a new managed test profile. During a
maintenance window change only its predictable interface name using the lab's
normal provisioning method. Check rediscovery, saved activation and AP
continuity. Restore the name before repeating install preflight. An unsupported
driver, duplicate identity or unverified AP must block changes. Record the
result separately from software checks.

For a hardware-free run use `bash products/impact-vpn/simulate.sh` and open
the printed loopback URL. Use only the displayed sample. Exercise the demo
controls for DNS failure, address failure during join, timeout, adapter removal
and recovery. Confirm the simulated status disclaimer remains visible.
