# Landing page preview

The static page deliberately does not claim protection or collect credentials.
Preview locally from the repository root:

```sh
python3 -m http.server 8080 --bind 127.0.0.1 --directory products/impact-vpn/web
```

Open http://127.0.0.1:8080 on the same machine.

## Appliance deployment preflight

The example files are not automatically installed. Confirm the LAN interface
has 192.168.50.1/24, the WAN is separate, and firewall input policy blocks WAN
access to the portal. Inspect existing listeners with ss -lntup and active
NetworkManager profiles before changing anything. Do not start a second
dnsmasq instance or replace existing DHCP configuration.

After the LAN and firewall are verified, copy the two web assets into a
dedicated root-owned /var/www/impact directory. Review the Nginx example,
enable it using the distribution's site configuration mechanism, run nginx -t,
and reload only after successful validation. Add the DNS fragment to the
existing LAN DNS service using its supported configuration mechanism.
NetworkManager shared mode requires its own dnsmasq configuration mechanism.

Verify from a LAN client that both names resolve to the gateway, the page
loads without internet access, and WAN clients cannot access it. No credentials
or configuration changes are permitted over this HTTP preview.

## Pending

Authenticated HTTPS administration, managed enrollment, authoritative VPN
status, AP provisioning and hardware acceptance are separate implementation
milestones. No automatic networking changes are performed by this preview.
