# libNetworkForge

A reusable Python library for Linux network management and embedded travel
routers. NetworkForge separates hardware discovery, router configuration,
NetworkManager integration and deployment from application-specific UI code.

Originally extracted from OpenRoadCode's portable_router branch, it is intended
for standalone use and integration into other applications.

## Capabilities

| Capability | Status |
| --- | --- |
| Linux interface discovery, driver and USB identity inspection | Implemented |
| TOML configuration and Wi-Fi AP capability validation | Implemented |
| Ethernet uplink with WPA2 Wi-Fi LAN (2.4 or 5 GHz) | Implemented; hardware validation pending |
| Shared IPv4 LAN with NetworkManager-managed DHCP, DNS and NAT | Configured; client testing pending |
| Private password files and atomic managed keyfile creation | Implemented |
| Explicit install, start, stop and remove operations | Implemented |
| UUID-based activation, lifecycle locking and runtime IPv4 verification | Implemented |
| Renegade installer and optional systemd boot activation | Implemented; deployment testing pending |
| Existing hotspot status and default-route inspection | Implemented |
| USB tethering, Wi-Fi WAN and automatic failover | Planned |
| Wired LAN, custom DNS, VPN and kill switch | Planned |
| WPA3, 6 GHz AP, REST API and continuous health monitoring | Planned |

Implemented means code exists, not that every distribution or adapter has been
qualified. The initial target is the Libre Computer Renegade (ROC-RK3328-CC)
with a BrosTrend AXE3000 USB adapter (expected mt7921u driver and 0e8d:7961 USB
ID). Actual AP support, firmware and interface names must be verified.

## Getting started

Use a Debian or Ubuntu Linux system with Python 3.11+, NetworkManager,
iproute2, iw, ethtool and USB utilities. Systemd is needed for the supplied
deployment service, not for the Python library itself.

For the target device, follow the [Renegade deployment guide](deploy/renegade/README.md).
For development or read-only exploration:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
networkforge-probe --help
networkforge-provision --help
```

The supported managed deployment interface is:

| Command | Purpose |
| --- | --- |
| networkforge-probe | Discover network interfaces and capabilities |
| networkforge-provision validate --config PATH | Check configuration and detected hardware |
| networkforge-provision install --config PATH | Write and load an inactive managed hotspot |
| networkforge-provision start --config PATH | Activate and verify the managed hotspot |
| networkforge-provision stop --config PATH | Deactivate the managed hotspot |
| networkforge-provision remove --config PATH | Remove an inactive managed hotspot |

Mutating provisioning commands require root. Never activate an AP on the
interface carrying your management connection. Keep a wired or local console.

## Documentation

- [Architecture and safety model](docs/architecture.md)
- [Configuration reference](docs/configuration.md)
- [Renegade deployment](deploy/renegade/README.md)
- [Hardware acceptance tests](docs/hardware-validation.md)
- [Development and quality gates](CONTRIBUTING.md)

## Project scope

NetworkForge delegates routing, DHCP, DNS and NAT to NetworkManager's shared
IPv4 mode. It does not implement a DHCP server, firewall or VPN protocol.
The existing upstream connection must already be configured; the initial
implementation does not force traffic onto a particular WAN or prove internet
reachability. A default route is only a routing indicator.

## Network inspection

See the [discovery API and CLI](docs/discovery.md) for read-only snapshots,
resolver diagnostics and authorized local host discovery.

## NetworkForge Explorer

Install the optional local interface with `python -m pip install -e '.[web]'`
and start `networkforge-discover serve`. Open <http://127.0.0.1:8080>.
The service inspects local configuration on request. Active diagnostics and
discovery require explicit actions. See the [Explorer operator and API guide](docs/explorer.md)
for Debian setup, subnet approval, HTTPS, tests and deployment.
