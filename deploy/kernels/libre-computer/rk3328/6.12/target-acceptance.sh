#!/usr/bin/env bash
# Collect diagnostics only; never bind, unload, install or reboot.
set -u
section() { printf '\n===== %s =====\n' "$1"; }
inspect() {
    if command -v "$1" >/dev/null 2>&1; then
        "$@" || printf 'Diagnostic failed: %s\n' "$*" >&2
    else
        printf 'Unavailable: %s\n' "$1" >&2
    fi
}
section Kernel
inspect uname -a
section Boot
inspect findmnt /
inspect findmnt /boot/efi
inspect grub-editenv list
section Network
inspect ip -brief link
inspect ip -brief address
inspect ip route
section USB
inspect lsusb
inspect lsusb -t
section Video
inspect v4l2-ctl --list-devices
section Encoder
for node in ff340000.vepu ff340800.iommu; do
    path="/sys/bus/platform/devices/$node"
    if [[ -e "$path" ]]; then
        printf 'Present: %s\n' "$node"
        if [[ -L "$path/driver" ]]; then readlink "$path/driver"; fi
    else
        printf 'Absent: %s\n' "$node"
    fi
done
section Modules
inspect lsmod
section IOMMU
inspect ls -l /sys/kernel/iommu_groups
section Kernel-log
inspect dmesg --level=err,warn
printf '\nDiagnostics only; hardware acceptance requires manual review.\n'
