# Repeatable Impact VPN demonstration appliance

## Validated baseline (2026-12-11)

Target: Libre Computer ROC-RK3328-CC, Debian Bookworm,
6.12.73-forge-foundation-r1, RTL8852CU USB adapter (0bda:c832).
The matching out-of-tree driver was built and installed using DKMS.
Ethernet is the intended uplink; the dedicated wireless AP uses 5 GHz
channel 36, WPA2-CCMP, and 192.168.50.1/24. Use a unique Wi-Fi password.
NetworkManager shared mode supplies DHCP, DNS and ordinary internet
forwarding. The LAN DNS names are impact.vpn and impact.home.arpa.

See appliance-provisioning.md for initial hardware and LAN setup.
The scripts below require an existing operational AP, installed Nginx
dedicated to Impact, existing site symlink and document root, and reviewed
LAN/WAN firewall isolation. They are not a bare-metal installer.

## Repeat provisioning

From the approved feature/impact-vpn checkout, ensure no merge is in
progress and update with git pull --ff-only.

Run the read-only plan:

    bash products/impact-vpn/deployment/provision-existing-appliance.sh plan

After reviewing the prototype's unprotected forwarding, firewall isolation
and dedicated Nginx configuration, run:

    sudo env IMPACT_UNPROTECTED_PROTOTYPE=yes IMPACT_DEDICATED_NGINX=yes IMPACT_LAN_REVIEWED=yes IMPACT_PORTAL_LANDING=demo bash products/impact-vpn/deployment/provision-existing-appliance.sh install

The combined entry point applies the existing AP persistence, Nginx
readiness and portal deployment scripts. Stages are individually repeatable;
the entire sequence is not an atomic transaction. Inspect errors before
retrying. The combined entry point itself still needs target validation.

For website-only updates, use deploy-portal.sh install with
IMPACT_LAN_REVIEWED=yes and IMPACT_PORTAL_LANDING=demo. Explicitly select
status instead to restore the informational landing page.

## Regression cases

- NetworkManager terse output escapes MAC address colons. Disable escaping
  before validation, normalize case, and report failing preflight checks.
- Match the AP to its hardware MAC rather than a volatile interface name.
- Nginx must wait for the LAN address before its vendor ExecStartPre test.
  Retry failed startup rather than binding to all interfaces.
- Nginx reload is asynchronous. Poll for the expected response body and
  demo-specific CSP before declaring success; verify every deployed asset.
  Restore previous files and configuration on failed portal acceptance.
- Demo JavaScript is allowed only on the demo route. Root demo mode uses
  Nginx index resolution to that route. Preserve the informational page.
- The demo offers My Home, My Work and Impact VPN, with geographic region
  selection only for Impact. All connections are explicitly simulated.

## Acceptance and remaining work

The maintainer confirmed successful website deployment after the reload
retry correction (09fc16b). AP and portal startup configuration were
reported working after the MAC parsing correction. Independently repeat
cold-boot acceptance over wired SSH and from a wireless client: verify
driver, AP mode, DHCP, DNS, root dashboard, destination selection,
offline portal access and no failed services. Verify WAN isolation.

Fresh installation, automatic driver provisioning, full runtime recovery,
real VPN enforcement, secure enrollment, automated regression coverage
and hosted Forge CI validation remain outstanding. Do not describe this
prototype as providing actual VPN protection.
