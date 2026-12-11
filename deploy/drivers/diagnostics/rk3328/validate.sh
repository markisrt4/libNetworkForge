#!/usr/bin/env bash
# Read-only module and target checks; never bind or unload hardware.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
module=forge_vepu_probe.ko
test -f "$module"
release=$(uname -r)
vermagic=$(modinfo -F vermagic "$module")
printf 'Running kernel: %s\nModule vermagic: %s\n' "$release" "$vermagic"
test "${vermagic%% *}" = "$release"
sha256sum "$module"
modinfo "$module"
device=/sys/bus/platform/devices/ff340000.vepu
test -d "$device"
if test -L "$device/driver"; then
    printf 'Encoder already bound: %s\n' "$(readlink "$device/driver")" >&2
    exit 1
fi
for name in rk_vcodec forge_vepu_probe; do
    if test -d "/sys/module/$name"; then
        printf 'Module already loaded: %s\n' "$name" >&2
        exit 1
    fi
done
printf 'Read-only preflight passed; active testing not authorized by this check.\n'
