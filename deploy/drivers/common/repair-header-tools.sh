#!/usr/bin/env bash
# Repair modpost in an extracted, writable ARM64 header tree.
set -euo pipefail
[[ $# == 1 ]] || { echo "Usage: bash repair-header-tools.sh HEADERS" >&2; exit 2; }
headers=$(realpath "$1")
[[ $(uname -m) == aarch64 ]]
test -s "$headers/Module.symvers"
cd "$headers/scripts/mod"
hostcc=${HOSTCC:-/usr/bin/gcc}
# Check versioned libc requirements as well as shared-library presence.
# ld.so --list alone can succeed even when a required GLIBC_x.y is absent.
loader=/lib/ld-linux-aarch64.so.1
if dependencies=$(ldd -v ./modpost 2>&1) &&
   ! grep -Eq "not found" <<< "$dependencies"; then
    echo "modpost already compatible"
    exit 0
fi
echo "modpost has unresolved shared-library or symbol-version requirements; rebuilding"
for source in modpost.c file2alias.c sumversion.c symsearch.c elfconfig.h devicetable-offsets.h; do
    test -s "$source"
done
tmp=$(mktemp -d "$PWD/.repair.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
"$hostcc" -O2 -Wall -I"$headers/scripts/include" -idirafter "$headers/include" \
    modpost.c file2alias.c sumversion.c symsearch.c -o "$tmp/modpost"
if ! dependencies=$(ldd -v "$tmp/modpost" 2>&1) ||
   grep -Eq "not found" <<< "$dependencies"; then
    echo "Rebuilt modpost still has unresolved library requirements" >&2
    exit 1
fi
"$loader" --list "$tmp/modpost"
readelf -h "$tmp/modpost" | grep 'AArch64'
if [[ ! -e modpost.original ]]; then
    cp -p modpost modpost.original
fi
mv "$tmp/modpost" modpost
echo "Repaired native modpost"
