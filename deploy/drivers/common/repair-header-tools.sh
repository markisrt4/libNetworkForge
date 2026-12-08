#!/usr/bin/env bash
# Repair modpost in an extracted, writable ARM64 header tree.
set -euo pipefail
[[ $# == 1 ]] || { echo "Usage: bash repair-header-tools.sh HEADERS" >&2; exit 2; }
headers=$(realpath "$1")
[[ $(uname -m) == aarch64 ]]
test -s "$headers/Module.symvers"
cd "$headers/scripts/mod"
hostcc=${HOSTCC:-/usr/bin/gcc}
# The dynamic loader checks dependencies without executing modpost.
loader=/lib/ld-linux-aarch64.so.1
if "$loader" --list ./modpost >/dev/null 2>&1; then
    echo "modpost already compatible"
    exit 0
fi
for source in modpost.c file2alias.c sumversion.c symsearch.c elfconfig.h devicetable-offsets.h; do
    test -s "$source"
done
tmp=$(mktemp -d "$PWD/.repair.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
"$hostcc" -O2 -Wall -I"$headers/scripts/include" -idirafter "$headers/include" \
    modpost.c file2alias.c sumversion.c symsearch.c -o "$tmp/modpost"
"$loader" --list "$tmp/modpost"
readelf -h "$tmp/modpost" | grep 'AArch64'
if [[ ! -e modpost.original ]]; then
    cp -p modpost modpost.original
fi
mv "$tmp/modpost" modpost
echo "Repaired native modpost"
