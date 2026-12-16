# Network discovery

The Python 3.11+ package exposes JSON-compatible TypedDict records. Consumers
can serialize them with json.dumps. Keep snapshots and diagnostic results
private. They can contain local addressing, device identifiers and VPN policy.

## Local display and service integration

```python
from networkforge.discovery import preferred_ipv4, snapshot

address = preferred_ipv4()  # str | None
label = address or "No selected IPv4 address"
state = snapshot()
for assignment in state["addresses"]:
    print(assignment["interface"], assignment["subnet"])
```

For an ORC display, call preferred_ipv4 alone. A UDP socket asks the kernel
which source it would select for 192.0.2.1 without transmitting data. Pass a
numeric destination to reflect a particular VPN or LAN policy. The result
may be None on an isolated LAN or when socket access is restricted. It needs
no executable, network management privileges, HTTP library or DNS.

Inspection reuses InterfaceProbe's sysfs location and platform tool detection.
It reads iproute2 JSON directly to preserve multiple addresses, down links,
VPN tables and routing selectors without querying driver management tools.
No provisioning backend runs. Snapshot reads are sequential, each ip command
limited to two seconds. Call blocking APIs from a worker in GUI or async services.

| Snapshot field | Meaning |
| --- | --- |
| observed_at | UTC ISO 8601 snapshot timestamp |
| lan, vpn | Nullable LAN and tunnel IPv4 selections |
| upstream_dns | Non-loopback servers visible through systemd-resolved |
| interfaces | Link records with nullable mac, name, administrative up flag, operational state, kind and nullable sysfs virtual classification |
| addresses | Address records with interface, IPv4 string, prefix length and subnet CIDR |
| routes, defaults | Route per next hop with table string, destination, interface, optional gateway and preferred source, metric and kind. Defaults include gatewayless unicast routes |
| rules | Rule priority, optional table and original kernel selectors |
| gateways, preferred | Distinct default gateway strings and nullable selected IPv4 |
| neighbors | Neighbor records with interface, ip, nullable mac and state flags |
| dns | Ordered unique resolv.conf nameservers, possibly a local stub |
| missing_tools, warnings | Missing executables and failed reads. Empty lists can reflect restricted access |

The LAN and VPN selectors rank eligible assignments separately. They prefer
the routed source within each group, then non-link-local addresses, lower
default-route metrics, interface names and numeric addresses. An isolated LAN
needs no default route. Ethernet and Wi-Fi typically both report ether.
Loopback, down links and veth endpoints are excluded. Tunnel classification
uses link kinds and common tunnel names. UNKNOWN operational state is accepted
on administratively up links, as is common for tunnels. Virtual bridges can
serve real LANs. Inspect the full assignment list for ambiguous topologies.

## Diagnostics

```python
from networkforge.discovery import diagnose, snapshot

report = diagnose(snapshot(), hostname="example.com", timeout=2, retries=1)
for probe in report["resolvers"]:
    print(probe["target"], probe["answers"], probe["latency_ms"])
```

Only diagnose initiates these connectivity tests. It sends the query name to each visible
server via dig and uses ping for default gateways. Pass internet as a numeric
IPv4 address to enable an independent external echo test. Choose a permitted
target. Report contains hostname, resolvers, gateways, nullable internet and
advice. Each Probe contains target, ok, latency_ms (elapsed time including
command startup), IPv4 answers and detail. The timeout is per command, up to
60 seconds. ICMP filtering can mask connectivity. Direct A queries do not
model NSS, split DNS or automatic resolver fallback. A missing A record alone
cannot establish a resolver outage.

The retries keyword (0–4, default 0) requests additional samples even after
success. Each command has its own timeout. Budget for (retries + 1) times
the number of targets times timeout. Every Probe exposes attempts in order.
Attempt.outcome values are success, timeout, nxdomain, servfail, no_ipv4,
unavailable and failed. Access these mapping keys with square brackets.
A probe succeeds if any sample succeeds. A mixture sets intermittent.
The legacy latency_ms and answers describe the last success or last failure
if none succeeded. elapsed_ms includes process overhead. protocol_ms is
nullable and comes from dig query time or ping round-trip time.

Connectivity reports internet for a successful configured external echo,
local for a reachable gateway or responding non-loopback resolver, offline
when failed probes coincide with no observed path and complete inspection,
or untested for insufficient evidence. Health reports healthy, degraded,
offline or untested. Mixed results can give internet with degraded health.
Use an actual external address for internet. These are evidence summaries,
not guarantees of application availability.

The configured dns list remains separate from upstream_dns, read from
`/run/systemd/resolve/resolv.conf` when present. Setting include_upstream=True
queries the ordered union directly and may bypass local DNS policy. It is off
by default. Per-link split DNS routing cannot be inferred from that file.

## Authorized local discovery

```python
from networkforge.discovery import Device, scan


async def inventory(approved_subnet: str) -> list[Device]:
    return await scan(approved_subnet, authorized=True, timeout=15, max_addresses=256)
```

The caller must establish authorization before setting the flag. Services
must enforce access controls independently. Only canonical RFC1918 ranges
of /24 or narrower contained in one active Ethernet, bridge or VLAN assignment
are accepted. Nmap uses ARP host discovery with port scanning and DNS disabled.
No privileges are requested. Hostnames are normally absent. parse_hosts also
accepts trusted XML with names. Results deduplicate by IPv4 within the link,
prefer XML MACs over neighbor cache entries and include nullable hostname,
mac and vendor plus observed_at in UTC. Cache entries alone cannot prove life.

Invalid CIDRs raise ValueError. DiscoveryError indicates rejected scope,
unavailable backend, execution failure, invalid XML or timeout. The limit
(up to 120 seconds) applies to Nmap. Cancellation kills and reaps the child.
Snapshot worker reads may finish in the background.

Set max_addresses from 1 through 256 to tighten the default 256-address
ceiling, including network and broadcast addresses. The direct link and
authorization checks always apply. The optional reverse_dns and mdns flags
enable PTR via dig and Avahi via avahi-resolve-address, in that order, only
for missing names. These queries disclose addresses to resolvers or local
peers. Both default off. The lookup_timeout is one second by default, at most
five per query, with four concurrent lookups and an additional overall name
budget of min(timeout, 10) seconds. Missing tools and timeouts leave null names.
Avahi requires a running local service and is optional.

Scan results mark is_local and is_gateway using the selected link's assignments
and default next hops. Local MACs come from the link when available. Only live
XML records are returned. A host omitted by the backend has no role record.
locally_administered is null for absent or invalid identifiers. Locally
administered addresses never receive vendor labels, including XML labels.
Global unicast addresses can use an XML vendor or a six-digit OUI match from
the installed Nmap nmap-mac-prefixes file under /usr/share/nmap or the Termux
prefix. This is an offline registrant hint. The database remains part of the
host's licensed Nmap installation under its applicable
[Nmap license](https://nmap.org/book/man-legal.html) and distribution terms.
No database is downloaded, copied into the repository or shipped in packages.

## Host setup

Run `bash ci/setup_quality_env.sh --check-discovery` for a read-only tool
check (exit 1 for missing commands). The same check is the default for
`bash scripts/provision_discovery.sh`. Explicit --install on that script
installs missing tools only and verifies them again. Use an account already
authorized for package installation with current package indexes. The script
never invokes sudo. On Debian and Ubuntu it maps ip, ping, dig and nmap to
iproute2, iputils-ping, dnsutils and nmap. Termux uses pkg and Android's
existing ping when available. Missing Android ping is reported separately.

For combined setup, `bash ci/setup_quality_env.sh --with-discovery` runs
the native installer first and continues through the existing Forge CI
bootstrap and Python provisioning. Default quality setup remains unchanged.
Tool presence alone does not establish permission to use netlink or ICMP.

## Console and validation

Run networkforge-discover with status, interfaces, addresses, routes,
gateways, dns, neighbors, diagnose or scan. Output is indented JSON by
default. Use --json for compact output. The routes view includes rules and
defaults. Use status for warnings. Completed reports exit zero even when
individual probes fail. Request errors exit two.

```sh
networkforge-discover status --json
networkforge-discover diagnose --hostname example.com --timeout 2 --retries 1
networkforge-discover scan --help
```

The diagnose command also accepts --include-upstream. The scan options
--max-addresses, --reverse-dns, --mdns and --lookup-timeout correspond to
the API keywords. Authorization still requires --authorized.

On Debian, Raspberry Pi and Renegade validate iproute2 JSON, sysfs classification,
VPN selection and optional iputils-ping, dnsutils and Nmap permissions in an
authorized lab. On Termux verify restricted netlink and sysfs behavior and
the prefix-specific resolv.conf. Android system DNS may be invisible. Confirm
partial snapshots and local address selection independently of these tools.

## OpenRoadCode Settings integration

The optional [Explorer service](explorer.md) consumes the same library.
A Settings screen needs only the core package. For a single routed address
use preferred_ipv4(). For additional fields in a GUI event loop use the
following coroutine from a background task.

```python
from networkforge.discovery import AddressSummary, async_address_summary


async def read_settings() -> AddressSummary:
    return await async_address_summary()
```

Alternatively use `address_summary(state, report)` with matching observations.
No probe runs automatically. The result contains nullable preferred, lan, vpn
and interface fields, local (connected, offline or unknown), internet
(confirmed, unconfirmed, untested or unavailable) and UTC observed_at.
The interface follows the selected routed address, then LAN or VPN.
Connected means an eligible local address exists. Display failed echoes as
unconfirmed. Refresh on network changes and discard stale reports.

Discovery accepts optional expected_interface and manufacturer keywords.
A mismatch rejects the operation before Nmap. Setting manufacturer=False
omits vendor labels and skips the offline prefix database.
