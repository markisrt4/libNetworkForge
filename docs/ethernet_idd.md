# Ethernet Interface Design Description (IDD)

This registry describes the LAN protocols provisioned by libNetworkForge.
NetworkManager owns the shared IPv4 services. libNetworkForge manages
configuration and activation through its CLI and does not bind a Python
network listener.

## Port registry

| Port | Interface | Owner | Transport | Role |
| ---: | --- | --- | --- | --- |
| 67 | Managed shared IPv4 LAN | NetworkManager-managed DHCP service | UDP | Receives IPv4 address configuration requests from clients. |
| 68 | LAN clients | DHCP client on each attached device | UDP | Receives DHCP replies. This is a client port. |
| 53 | Managed shared IPv4 LAN | NetworkManager-managed DNS forwarder | UDP and TCP | Resolves names for LAN clients in the ordinary shared IPv4 profile. |

The LAN address and interface come from the active connection configuration.
The same LAN protocols apply when clients connect through a managed Wi-Fi AP.
NetworkManager supplies IPv4 forwarding and NAT through the uplink. These
services belong to the LAN profile. DNS isolation and routing policy can
restrict port 53 in profiles that configure those policies.

See the [configuration reference](configuration.md), [architecture](architecture.md),
and [hardware validation guide](hardware-validation.md) for setup and on-device
verification. The repository also has [DHCP lifecycle tests](../tests/test_common_dhcp.py)
and [DNS firewall rule tests](../tests/test_dns_firewall.py).
