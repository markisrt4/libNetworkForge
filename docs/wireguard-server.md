# Managed WireGuard server

Install NetworkManager with WireGuard support, the kernel WireGuard module,
wireguard-tools, iproute2 and nftables. Install qrencode if you need QR exports.
The administration command runs as root. Examples assume the package is
installed under `/opt/networkforge/venv` and its bin directory is on your PATH.

```sh
sudo install -d -m 0755 /etc/networkforge
sudo networkforge-vpn-server install --ingress eth0 \
  --address 10.77.0.1/24 --address fd77:77::1/64
sudo networkforge-vpn-server enroll laptop
sudo networkforge-vpn-server list
sudo networkforge-vpn-server export laptop --endpoint vpn.example.org:51820 \
  --route 10.77.0.0/24 --route fd77:77::/64 --output /root/laptop.conf
sudo networkforge-vpn-server start
sudo networkforge-vpn-server status
```

The server listens on UDP 51820 by default. The nftables input chain permits
that port through the designated ingress interface and drops it on other
interfaces. Open the port on the named interface in any independent host
firewall and forward it at an upstream router if required. The server drops
tunnel traffic addressed to the host. Choose an unused UDP port, a dedicated
tunnel interface, and tunnel subnets distinct from every host and client route.

Add `--lan eth1 --lan-network 192.168.50.0/24` at install to allow access to a
LAN. Route the VPN subnets back to the server at the LAN gateway. Add
`--uplink eth0 --masquerade` to forward public internet traffic with source NAT
for the configured tunnel families. When omitting NAT, route the VPN subnets
back to the server at the uplink gateway. Explicitly list site-local routed
prefixes with `--lan-network` even when LAN access is disabled. This is
especially important for publicly numbered LANs sharing the uplink. With
`--allow-peer-forwarding`, enrolled peers can initiate traffic to each other.
Without that flag, peer-to-peer traffic is dropped. Forwarding modes require
the relevant host sysctls (`net.ipv4.ip_forward=1` and
`net.ipv6.conf.all.forwarding=1`). On IPv6 uplinks using router advertisements,
qualify the uplink's `accept_ra` setting with forwarding enabled.

Export routes explicitly. For an internet gateway, use `--route 0.0.0.0/0`
and add `--route ::/0` where IPv6 is supported. The optional `--qr` flag
writes an SVG QR code instead of a configuration file. Both contain private
credentials. Transfer them securely and remove unneeded copies.

```sh
sudo install -m 0644 deploy/systemd/networkforge-vpn-server.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now networkforge-vpn-server.service
sudo networkforge-vpn-server revoke laptop
sudo networkforge-vpn-server remove-peer laptop
sudo systemctl disable --now networkforge-vpn-server.service
sudo networkforge-vpn-server remove
```

Use `recover` after an interrupted manual operation. Under systemd, the
supervisor checks activation and policy every five seconds and recovers when
they differ. Manage supervised shutdown through systemd. Enrollment changes
cycle the interface, including a short outage for existing peers. Revocation
retains the peer name and address reservation. Removal releases both. The old
credential remains invalid after a new peer receives the address. The lock
file and private directory may remain after removal.

## Architecture and coexistence

The protocol-independent configuration, peer allocation, lifecycle contract,
policy intent and private state storage are shared building blocks for an
OpenVPN adapter. WireGuard adds key generation, enrollment credentials, client
exports, NetworkManager rendering, and kernel verification. The state snapshot
is the source of truth. Mutations serialize across processes, deactivate the
server before committing new peer authorization, and rebuild the inactive
NetworkManager profile from that snapshot. The nftables table is installed
before activation. Recovery verifies the server's interface, public key,
listen port, peer host routes and firewall fingerprint.

The server uses a distinct connection UUID and nftables table. It installs no
default route or policy-routing rule. Its forwarding rules are scoped to the
server tunnel and require explicitly selected egress interfaces. Independent
firewall drops still apply, including the existing client VPN forwarding
guard. Use a separate LAN interface if the server must reach a LAN while the
client protects a different LAN. If another host policy routes packets away
from the configured server uplink, server forwarding remains blocked. Changing
host routing or flushing nftables behind the service can interrupt service
until recovery. Treat the host firewall and routing configuration as trusted
administrative resources.

## Qualification

Run the unit and integration suite using the pinned Forge CI environment.
Run the opt-in kernel tests as root on disposable Linux with WireGuard,
network namespaces, nftables, iproute2 and ping.

```sh
sudo NETWORKFORGE_KERNEL_TESTS=1 .venv-quality/bin/python -m pytest tests/test_managed_wireguard_server_kernel.py
sudo env TMPDIR=/tmp NETWORKFORGE_NM_TESTS=1 .venv-quality/bin/python -m pytest tests/test_wireguard_server_nm_integration.py
```

Run NetworkManager acceptance on a disposable host with a running NetworkManager
daemon and UDP 51839 available. On Debian or Ubuntu, the `network-manager`,
`wireguard-tools`, `nftables`, and `iproute2` packages provide `nmcli`, `wg`,
`nft`, and `ip` respectively. The acceptance command uses `/tmp` to give
pytest a root-owned path for server state.
Validate separately on the deployment router with NetworkManager and systemd. Check cold boot,
NetworkManager and nftables restarts, IPv4 and IPv6 handshakes, LAN access
with a return route, internet NAT, peer isolation, re-enrollment after
revocation and simultaneous client loss and recovery. Monitor the protected
client LAN for plaintext egress throughout the client-loss checks.
