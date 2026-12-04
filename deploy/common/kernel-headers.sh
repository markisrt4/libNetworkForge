#!/usr/bin/env bash
# Repair only the known incompatible modpost host executable.
repair_modpost() (
    set -euo pipefail
    local kdir=$1 work target
    target="$kdir/scripts/mod/modpost"
    if ldd "$target" 2>&1 | grep -q 'GLIBC_.*not found'; then
        work=$(mktemp -d "${TMPDIR:-/tmp}/networkforge-modpost.XXXXXX")
        trap 'rm -rf "$work"' EXIT
        cd "$kdir/scripts/mod"
        /usr/bin/gcc-12 -O2 -Wall -std=gnu11 \
            -I"$kdir/scripts/include" -I"$kdir/scripts/mod" \
            modpost.c file2alias.c sumversion.c symsearch.c -o "$work/modpost"
        ldd "$work/modpost"
        "$work/modpost"
        if [[ ! -e "$target.original" ]]; then
            cp -a "$target" "$target.original"
        fi
        install -m 0755 "$work/modpost" "$target"
    fi
)
