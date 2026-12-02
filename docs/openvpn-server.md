# Managed OpenVPN server

The server uses OpenVPN 2.6 or later on Linux, OpenSSL 1.1.1 or later, systemd,
iproute2, nftables and the kernel TUN driver. The administrative commands run
as root. The systemd unit expects the package in `/opt/networkforge/venv`.
Install the OpenVPN client software on each device and import its exported
profile.

```sh
sudo install -d -m 0755 /etc/networkforge
sudo /opt/networkforge/venv/bin/networkforge-openvpn-server install \
  --ingress eth0 --address 10.79.0.1/24 --address fd79::1/64 \
  --lan eth1 --lan-network 192.168.50.0/24
sudo /opt/networkforge/venv/bin/networkforge-openvpn-server enroll laptop
sudo /opt/networkforge/venv/bin/networkforge-openvpn-server export laptop \
  --host vpn.example.org --output /root/laptop.ovpn
sudo install -m 0644 deploy/systemd/networkforge-openvpn-server.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now networkforge-openvpn-server.service
sudo /opt/networkforge/venv/bin/networkforge-openvpn-server status
```

The listener uses IPv4 UDP port 1194 by default. It carries both IPv4 and
IPv6 tunnel traffic when both subnets are configured. Open the UDP port on
the ingress interface in any independent host firewall. Configure port
forwarding on an upstream router if needed and pass `--port` to the export
command if the external port differs. Use an unused port, a distinct tunnel
interface, and subnets that do not overlap WireGuard, other tunnels, or host
routes.

LAN access requires a LAN interface and explicitly listed prefixes. The
LAN needs return routes to the tunnel subnets. Internet forwarding requires
`--uplink` and optionally `--masquerade` if the upstream has no return route.
List site-local routes with `--lan-network` even when LAN access is disabled
to exclude publicly numbered LANs sharing the uplink from internet access.
Set `net.ipv4.ip_forward=1` and, for IPv6 tunnels,
`net.ipv6.conf.all.forwarding=1` if forwarding is enabled. Enable
`--allow-peer-forwarding` to permit peer traffic through the kernel firewall.
Host-bound tunnel traffic is blocked, and other firewall policies, including
the protected client guard, continue to apply. The server pushes routes
based on these settings. Configure client-side DNS and traffic policy on
the client devices.

## Certificates and lifecycle

The server generates a dedicated CA, leaf
credentials (valid for 365 days), and a TLS control-channel key. The CA is
valid for 10 years. Back up the private registry at
`/etc/networkforge/openvpn-server/state.json` and protect exports as private
credentials. The daemon uses a runtime-only copy of the server key, CA
certificate, TLS key, and allowlist. The CA private key stays in the registry.

Stop the service before enrolling, revoking, removing a peer, or renewing the
server certificate. Start it to apply the updated registry. A revoked
enrollment retains the name and addresses. Remove the entry to release them.
Use `renew-peer NAME` to issue a replacement certificate without changing
the peer’s addresses. Export a new profile after renewal. Each issuance has a new certificate
identity, so an old profile cannot regain access even if the name and
addresses are reused. The `renew-server` command issues a new server leaf
under the existing CA and keeps existing client profiles usable.

```sh
sudo systemctl stop networkforge-openvpn-server.service
sudo /opt/networkforge/venv/bin/networkforge-openvpn-server revoke laptop
sudo systemctl start networkforge-openvpn-server.service
```

Use `networkforge-openvpn-server recover` to restart the managed service.
For permanent removal, disable and stop the unit, then run
`networkforge-openvpn-server remove`.

## Architecture and qualification

OpenVPN uses the shared address allocator, private registry and nftables
server policy. The adapter runs OpenVPN as a foreground process under systemd
with the firewall in place before launch. Exclusive client configuration
authorizes only the exact certificate identities in the active registry.
The address validation hook checks learned routes against each identity's
assigned addresses. The daemon supervisor tears down the tunnel on observed
firewall or forwarding drift and systemd attempts recovery.

The WireGuard client and server stacks maintain their own NetworkManager
profiles. OpenVPN installs no NetworkManager profile or host default route.
Use distinct interfaces, ports and subnets for concurrent operation. Qualify
cold boot, dual-stack LAN and NAT, certificate revocation, peer isolation,
and protected client egress during client failure on the deployment host.

The default Forge suite includes OpenVPN unit coverage. Opt in to real
OpenSSL issuance with OpenVPN installed and to encrypted namespace
connectivity on a disposable root-capable Linux host:

```sh
env NETWORKFORGE_OPENVPN_TESTS=1 \
  .venv-quality/bin/python -m pytest -v tests/test_openvpn_server_integration.py

sudo env TMPDIR=/tmp NETWORKFORGE_OPENVPN_TESTS=1 NETWORKFORGE_KERNEL_TESTS=1 \
  .venv-quality/bin/python -m pytest -v tests/test_openvpn_server_integration.py
```
