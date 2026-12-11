# Appliance provisioning

## Scope

This is a technician-only prototype procedure, not production VPN protection.
Use Ethernet or serial administration. Do not connect untrusted customers until
firewall isolation and VPN enforcement have been verified.

## Dependencies

Debian Bookworm, NetworkManager, dnsmasq-base, nginx, iw, curl, and
bind9-dnsutils (DNS diagnostics). Install the matching RTL8852CU module using
the hardware deployment infrastructure. Never force-load a mismatched module.

## Hardware preflight

Inspect uname -r, lsusb -t, dkms status, iw dev, iw reg get, nmcli device status,
and ip -4 route. Identify the AP adapter by persistent hardware identity;
interface names below are examples only. Confirm AP capability and a permitted
non-DFS channel without no-IR restrictions. Confirm a separate Ethernet WAN
and a non-overlapping LAN subnet.

## Initial AP

Create a dedicated NetworkManager Wi-Fi profile named impact-vpn-ap with
AP mode, WPA2-PSK/CCMP, IPv4 shared mode, 192.168.50.1/24, IPv6 disabled,
and autoconnect disabled during acceptance. Use a unique password entered
securely by the technician; never log it or commit it. Select the adapter
using its permanent MAC and current interface name. Use 5 GHz channel 36
where permitted, or a permitted 2.4 GHz channel.

## Migrate an existing AP

Record the original profile properties and active state before modification.
Do not create a second active AP on the same subnet. From Ethernet or serial,
deactivate the existing profile, modify its interface and permanent MAC,
band, channel and power-save settings, and reactivate on the selected device.
Preserve credentials, SSID and IP settings. On any failure restore the recorded
properties and original active state. Do not modify unrelated WAN profiles.
Explicitly review automatic connection behavior of the released adapter.

## Local portal

Install the repository web assets and reviewed Nginx site example as described
in preview.md. Bind the informational HTTP service to the LAN address.
Verify WAN input isolation separately. Install the DNS-only fragment in
/etc/NetworkManager/dnsmasq-shared.d/impact-vpn.conf; reactivate the AP to
reload its managed dnsmasq instance. Never start a competing DHCP/DNS server.
Validate nginx configuration before reload. Account for the LAN address
being unavailable during boot.

## Acceptance

Run the following on the appliance:

```sh
nmcli device status
iw dev
ip -br -4 address
ip -4 route
sudo ss -lntup
sudo nginx -t
dig @192.168.50.1 impact.vpn A +short
dig @192.168.50.1 impact.home.arpa A +short
curl --noproxy '*' --max-time 5 -I http://192.168.50.1/
```

Both DNS names must return 192.168.50.1. Verify actual AP visibility, phone
association, DHCP lease, DNS resolution and HTTP access from a separate
client. Verify WAN isolation, including SSH policy, before enabling customer
access. Shared mode alone does not provide VPN protection.

## Observed hardware checkpoint

Foundation R1: RTL8852CU DKMS build, installation, module load and USB
SuperSpeed binding succeeded. Missing header .config produced a warning
but did not prevent installation. The older RTL8723BU adapter was visible
in an independent scan but later logged beacon-valid-bit failures.
Migration to RTL8852CU at 5180 MHz succeeded in NetworkManager and
wpa_supplicant. The LAN address, managed DHCP/DNS listeners and HTTP 200
response were retained. Direct DNS queries, external client association,
WAN isolation and VPN protection remain unverified.

## Automation acceptance criteria

Implement read-only planning, persistent adapter selection, regulatory
validation, secure credential input, explicit WAN/LAN role ownership,
idempotent profile and portal deployment, dependency checks, startup
ordering, transactional rollback, and structured acceptance reports.
Reuse libNetworkForge primitives. Never silently enable unprotected
customer forwarding in production. Keep autoconnect disabled until
acceptance and explicit activation approval.
