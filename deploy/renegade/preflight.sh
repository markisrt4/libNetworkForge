#!/usr/bin/env bash
# Read-only diagnostics; no Wi-Fi secrets are requested.
set -u
echo "=== OS and kernel ==="
uname -a
cat /etc/os-release
echo "=== Python ==="
python3 --version
echo "=== NetworkManager ==="
nmcli --version
systemctl is-active NetworkManager
nmcli -f DEVICE,TYPE,STATE device status
echo "=== Interfaces ==="
ip -brief link
echo "=== USB ==="
lsusb
echo "=== Wireless capabilities ==="
iw list
echo "=== Regulatory domain ==="
iw reg get
