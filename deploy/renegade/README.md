# Renegade deployment

Initial target: Debian or Ubuntu with Python 3.11+, systemd, NetworkManager,
Ethernet WAN and a USB Wi-Fi adapter supporting AP mode. Run from a trusted
checkout on the router, not Termux. Keep a wired or local console available.

For the BrosTrend AXE5400 Realtek adapter, follow the
[driver recipe](../drivers/realtek/rtl8852cu/README.md) first.
The existing router configuration defaults to the MediaTek adapter; for
the observed Realtek hardware set interface to wlan1, driver to rtl8852cu,
USB ID to 0bda:c832 and channel to 36 after verifying actual interface identity.

To inspect the recipe from an independently verified Forge Platform checkout,
run:

```bash
NETWORKFORGE_PLATFORM_ROOT=/path/to/forge-platform bash deploy/renegade/install.sh --plan
```

The same setting selects the provider for `--drivers-only`. Set it only to a
trusted checkout pinned to a revision approved for the target kernel. Without
the setting, the installer uses the checked-in compatibility recipe. Regular
router provisioning continues to use this libNetworkForge checkout.

Install missing dependencies manually after reviewing the package transaction:

```bash
bash deploy/install-dependencies.sh --check
sudo bash deploy/install-dependencies.sh --install
```

The check is read-only. Installation skips apt entirely when all tools are present.

Installing NetworkManager on an existing system may change network management.
Do not proceed remotely without a recovery path. Firmware availability depends
on the distribution and kernel.

```bash
bash deploy/renegade/preflight.sh
sudo bash deploy/renegade/install.sh
sudoedit /etc/networkforge/router.toml
sudo sh -c 'umask 077; set -C; : > /etc/networkforge/wifi-password'
sudoedit /etc/networkforge/wifi-password
```

The password creation command refuses to overwrite an existing file. Use a WPA2 password of 8–63 printable ASCII
characters. Confirm actual interface names, USB identity and regulatory domain.

```bash
sudo /opt/networkforge/venv/bin/networkforge-provision --config /etc/networkforge/router.toml validate
sudo /opt/networkforge/venv/bin/networkforge-provision --config /etc/networkforge/router.toml install
sudo systemctl start networkforge-router
sudo systemctl status networkforge-router
```

Test client DHCP, DNS and internet connectivity before enabling boot startup:

```bash
sudo systemctl enable networkforge-router
```

To stop and remove the managed profile:

```bash
sudo systemctl disable --now networkforge-router
sudo /opt/networkforge/venv/bin/networkforge-provision --config /etc/networkforge/router.toml remove
```

Both deployment installers require systemd-analyze and verify the installed
service definitions against the actual deployment executable before their final
daemon reload. Verification failures stop the installer; installed files remain
for inspection. Neither installer enables or starts services.

The installer does not enable NetworkManager, activate the hotspot or change
the WAN configuration. The oneshot service represents explicit activation,
not continuous health monitoring. Hardware and distribution compatibility
must be verified locally.

## Protected WireGuard client deployment

Use a dedicated router with a local console. Do not enable the ordinary router
service alongside the protected VPN service.

```bash
sudo bash deploy/install-dependencies.sh --install
sudo bash deploy/renegade/install-vpn.sh
sudoedit /etc/networkforge/vpn-service.env
sudo sh -c 'umask 077; set -C; : > /etc/networkforge/wireguard.conf'
sudoedit /etc/networkforge/wireguard.conf
```

Configure the router and Wi-Fi password as above. The WireGuard configuration
must be private, use a numeric peer endpoint, and provide a default AllowedIPs
route for each configured tunnel address family. Supply DNS explicitly through
the VPN environment; do not include wg-quick hooks or DNS directives.

For the example environment values, validate and install inactive profiles:

```bash
sudo /opt/networkforge/venv/bin/networkforge-vpn validate \
    --router-config /etc/networkforge/router.toml \
    --config /etc/networkforge/wireguard.conf \
    --name travel --interface wg0 --dns 10.0.0.1 --table 1000 --priority 2000
sudo /opt/networkforge/venv/bin/networkforge-vpn install --dedicated-host \
    --router-config /etc/networkforge/router.toml \
    --config /etc/networkforge/wireguard.conf \
    --name travel --interface wg0 --dns 10.0.0.1 --table 1000 --priority 2000
```

Replace example values with those in the environment file. Disable the ordinary
router service before manually starting the VPN service:

```bash
sudo systemctl disable --now networkforge-router.service
sudo systemctl start networkforge-vpn.service
sudo systemctl status networkforge-vpn.service
sudo journalctl -u networkforge-vpn.service -n 50
```

Do not enable automatic VPN startup until boot-time isolation and real
NetworkManager deployment have been qualified. Kernel integration tests cover
encrypted IPv4 forwarding and route recovery, not the complete boot lifecycle.
Stopping the VPN retains its protective firewall and terminal rejection rules.
