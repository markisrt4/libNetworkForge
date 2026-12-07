# Managed VPN clients

NetworkForge runs a protected VPN for a dedicated Wi-Fi LAN. It loads the
forwarding guard before enabling LAN routes or starting the managed hotspot.
The guard blocks LAN traffic outside the tunnel, including DNS. It covers
forwarded LAN traffic. The router's own processes use the host routing policy.

Choose one client protocol per dedicated router. The WireGuard and OpenVPN
clients use the same guard and systemd units. A server may run independently
on a distinct interface with non-overlapping tunnel networks. Qualify that
combination on the target before deployment.

## WireGuard

Use the existing `networkforge-vpn` commands and systemd units. Select a
full-tunnel export from the [WireGuard server](wireguard-server.md), with
`--route 0.0.0.0/0` for IPv4 and `--route ::/0` when the tunnel also has IPv6.
Use a numeric endpoint in the export and configure an explicit DNS server
reachable through the tunnel.

## OpenVPN

Install OpenVPN 2.6+, the kernel TUN driver, iproute2, nftables, NetworkManager,
and the NetworkForge package. Export a profile from the
[managed OpenVPN server](openvpn-server.md) with a numeric IPv4 address in
`--host`. Copy it to the client host as a root-owned file with mode 0600.
Use the assigned addresses from the server's `list` output as
`--openvpn-address` arguments. IPv4 is required and IPv6 is optional.

The client accepts the server's inline certificate profile. It checks the
server certificate role and pinned name. NetworkForge applies the configured
local tunnel addresses and LAN-only policy routes and uses the explicitly
configured DNS servers. The OpenVPN daemon ignores pushed host routes, DNS,
and scripts. For internet access, enable forwarding on the remote VPN server.
For IPv6, the upstream must route the client's LAN prefixes through the VPN.

On a fresh dedicated Linux router, validate and install the inactive protected
hotspot profile. Adjust paths and addresses to match your deployment:

```sh
sudo /opt/networkforge/venv/bin/networkforge-vpn validate --protocol openvpn \
  --router-config /etc/networkforge/router.toml --config /etc/networkforge/client.ovpn \
  --name travel-openvpn --dns 10.66.0.53 --openvpn-address 10.79.0.2
sudo /opt/networkforge/venv/bin/networkforge-vpn install --dedicated-host --protocol openvpn \
  --router-config /etc/networkforge/router.toml --config /etc/networkforge/client.ovpn \
  --name travel-openvpn --dns 10.66.0.53 --openvpn-address 10.79.0.2
```

Install the existing `networkforge-vpn.service` and
`networkforge-vpn-guard.service` units. Copy and edit the OpenVPN example
environment file from `deploy/systemd/openvpn-client/`. Place its two
`.conf` files in the matching
`/etc/systemd/system/networkforge-vpn.service.d/` and
`/etc/systemd/system/networkforge-vpn-guard.service.d/` directories. Enable
both units and use systemd for lifecycle and status:

```sh
sudo systemctl daemon-reload
sudo systemctl enable networkforge-vpn-guard.service networkforge-vpn.service
sudo systemctl start networkforge-vpn.service
systemctl status networkforge-vpn.service
```

When switching an existing protected router, reconcile its owned guard and
routing protections while the LAN is isolated. The installer refuses to
replace another owner's firewall.

## Qualification

Run the default Forge suite, including `tests/test_openvpn_client.py` and
`tests/test_vpn_cli.py`. On a disposable router with a separate LAN client,
verify boot with the server unavailable, authenticated reconnection, IPv4
and optional IPv6 forwarding, routed DNS, and loss of the tunnel. During
failure and shutdown, observe the WAN to verify that no protected LAN
traffic escapes directly.
