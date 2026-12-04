#!/usr/bin/env bash
# Read-only hardware diagnostics.
set -euo pipefail
export LC_ALL=C
export PAGER=cat
uname -r
dkms status
modinfo -n 8852cu
lsusb -t
iw reg get
iw dev
nmcli device status
for iface in /sys/class/net/*; do
    [[ -L "$iface/device/driver" ]] || continue
    if [[ $(basename "$(readlink -f "$iface/device/driver")") == rtl8852cu ]]; then
        echo "Realtek interface: $(basename "$iface")"
        nmcli -f GENERAL,WIFI-PROPERTIES device show "$(basename "$iface")"
        phy=$(basename "$(readlink -f "$iface/phy80211")")
        iw phy "$phy" info
    fi
done
