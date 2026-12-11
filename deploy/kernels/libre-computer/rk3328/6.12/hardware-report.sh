#!/usr/bin/env bash
# Read-only acceptance report; does not load drivers or modify boot settings.
set -uo pipefail
log=$(mktemp "${TMPDIR:-/tmp}/renegade-acceptance.XXXXXX")
{
    echo "===== Kernel ====="
    uname -a
    cat /proc/cmdline
    echo "===== Storage ====="
    findmnt /
    lsblk -f
    echo "===== Network ====="
    ip -br link
    ip -br address
    for device in /sys/class/net/*; do
        printf '%s: ' "${device##*/}"
        readlink "$device/device/driver" || true
    done
    echo "===== Display ====="
    for status in /sys/class/drm/*/status; do
        [[ -f "$status" ]] || continue
        printf '%s: ' "$status"
        cat "$status"
    done
    echo "===== USB ====="
    lsusb -t
    echo "===== Video ====="
    ls -l /dev/video* /dev/media* /dev/mpp_service 2>/dev/null || true
    modinfo rk_vcodec 2>/dev/null || true
    echo "===== Loaded modules ====="
    lsmod
    echo "===== Kernel diagnostics ====="
    sudo dmesg | tail -150
} 2>&1 | tee "$log"
if command -v forge-clipboard >/dev/null; then
    forge-clipboard --full "$log"
elif command -v termux-clipboard-set >/dev/null; then
    termux-clipboard-set < "$log"
fi
printf 'Report: %s\n' "$log"
