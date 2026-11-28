# Hardware acceptance tests

Use a local console or independent wired management path. Never run destructive
network tests on the only connection to the device.

| Test | Acceptance criterion |
| --- | --- |
| Preflight | Correct adapter, driver, AP mode, regulatory domain and interface names |
| Install | Managed profile loads but stays inactive |
| Repeated install | Identical inactive profile is accepted without replacement |
| Start | Correct UUID, LAN interface and configured IPv4 prefix |
| Occupied LAN | Start refuses to displace an existing active connection |
| Client association | Client joins configured WPA2 SSID |
| DHCP | Client receives address, gateway and DNS on LAN subnet |
| DNS | Client resolves a known hostname |
| Internet | Client reaches a known HTTPS endpoint through Ethernet uplink |
| Stop | Managed UUID becomes inactive; upstream remains available |
| Remove | Inactive managed keyfile and loaded profile disappear |
| Reboot | After explicit service enablement, hotspot returns and client tests pass |

Record OS, kernel, NetworkManager version, adapter identity, test result and
relevant sanitized logs. Do not record Wi-Fi passwords or keyfile contents.

Useful read-only commands on the router:

```bash
bash deploy/renegade/preflight.sh
nmcli -f UUID,DEVICE connection show --active
ip -brief address
ip route
sudo journalctl -u networkforge-router --no-pager -n 80
```

On a Linux client, inspect addresses and routes, resolve a hostname and use
curl to reach an HTTPS endpoint. Test throughput with iperf3 against a trusted
wired LAN host to distinguish Wi-Fi performance from internet performance.
Record direction, band, channel, distance and throughput; do not infer a
performance guarantee from adapter marketing rates.

Hardware acceptance remains pending until these checks are performed.
