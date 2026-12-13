#!/usr/bin/env bash
# Compare imported symbol versions to the exact foundation kernel headers.
set -euo pipefail
tree=$1
module=$2
if grep -qx 'CONFIG_MODVERSIONS=y' "$tree/include/config/auto.conf"; then
    imports=$(mktemp)
    trap 'rm -f "$imports"' EXIT
    modprobe --show-modversions "$module" > "$imports"
    test -s "$imports"
    awk '
        NR == FNR { versions[$2] = tolower($1); next }
        versions[$2] != tolower($1) {
            print "Kernel symbol CRC mismatch or unknown import: " $2 > "/dev/stderr"
            failed = 1
        }
        END { exit failed }
    ' "$tree/Module.symvers" "$imports"
fi
