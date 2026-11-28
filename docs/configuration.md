# Configuration reference

Start with config/renegade.toml for the physical router or config/vm_bench.toml
for experimentation. These are templates, not automatically discovered settings.

| Section | Fields | Meaning |
| --- | --- | --- |
| router | name, profile | Stable router identity and descriptive profile |
| wan | connection_type, interface | Existing uplink; ethernet is the supported initial type |
| lan_wifi | enabled, interface | Enable AP and select Linux interface |
| lan_wifi | driver, usb_id | Optional expected hardware identifiers |
| lan_wifi | ssid, country | Network name and two-letter regulatory country |
| lan_wifi | band, channel | 2.4ghz, 5ghz or auto; channel 0 lets NetworkManager choose |
| lan_wifi | address | IPv4 address and prefix, such as 192.168.8.1/24 |
| lan_wifi | security, password_file | WPA2 and path to private password file |
| lan_ethernet | enabled, interface | Reserved; keep disabled |
| dns | mode, servers | Use automatic mode and empty server list |
| vpn | enabled, interface, kill_switch | Reserved; keep disabled |

The parser accepts some future configuration values that the provisioning
backend rejects, including WPA3 and 6 GHz. Country is configuration metadata;
verify the actual kernel regulatory domain independently. An explicit channel
requires an explicit supported band.

SSID length is 1–32 UTF-8 bytes. Passwords must be 8–63 printable ASCII
characters in a private regular file without group or other permissions.
Do not put passwords in TOML, Git, command arguments or diagnostic logs.

The router name determines the managed UUID. Keep it stable across upgrades.
Choose distinct WAN and LAN interfaces and a LAN subnet that does not overlap
the upstream network. Verify these settings before activation; automatic
subnet conflict detection is not implemented.

The validate command checks detected AP capability, expected driver and USB ID
and password file existence. Full keyfile and password validation occurs during
installation. A successful validate command does not prove upstream connectivity.
