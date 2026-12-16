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
| interfaces | Link records with name, administrative up flag, operational state, kind and nullable sysfs virtual classification |
| addresses | Address records with interface, IPv4 string, prefix length and subnet CIDR |
| routes, defaults | Route per next hop with table string, destination, interface, optional gateway and preferred source, metric and kind. Defaults include gatewayless unicast routes |
| rules | Rule priority, optional table and original kernel selectors |
| gateways, preferred | Distinct default gateway strings and nullable selected IPv4 |
| neighbors | Neighbor records with interface, ip, nullable mac and state flags |
| dns | Ordered unique resolv.conf nameservers, possibly a local stub |
| missing_tools, warnings | Missing executables and failed reads. Empty lists can reflect restricted access |

## Diagnostics

```python
from networkforge.discovery import diagnose, snapshot

report = diagnose(snapshot(), hostname="example.com", timeout=2)
for probe in report["resolvers"]:
    print(probe["target"], probe["answers"], probe["latency_ms"])
```

Only diagnose initiates these tests. It sends the query name to each visible
server via dig and uses ping for default gateways. Pass internet as a numeric
IPv4 address to enable an independent external echo test. Choose a permitted
target. Report contains hostname, resolvers, gateways, nullable internet and
advice. Each Probe contains target, ok, latency_ms (elapsed time including
command startup), IPv4 answers and detail. The timeout is per command, up to
60 seconds. ICMP filtering can mask connectivity. Direct A queries do not
model NSS, split DNS or automatic resolver fallback. A missing A record alone
cannot establish a resolver outage.

## Authorized local discovery

```python
from networkforge.discovery import Device, scan


async def inventory(approved_subnet: str) -> list[Device]:
    return await scan(approved_subnet, authorized=True, timeout=15)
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

## Console and validation

Run networkforge-discover with status, interfaces, addresses, routes,
gateways, dns, neighbors, diagnose or scan. Output is indented JSON by
default. Use --json for compact output. The routes view includes rules and
defaults. Use status for warnings. Completed reports exit zero even when
individual probes fail. Request errors exit two.

```sh
networkforge-discover status --json
networkforge-discover diagnose --hostname example.com --timeout 2
networkforge-discover scan --help
```

On Debian, Raspberry Pi and Renegade validate iproute2 JSON, sysfs classification,
VPN selection and optional iputils-ping, dnsutils and Nmap permissions in an
authorized lab. On Termux verify restricted netlink and sysfs behavior and
the prefix-specific resolv.conf. Android system DNS may be invisible. Confirm
partial snapshots and local address selection independently of these tools.
