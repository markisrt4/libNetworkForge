#!/usr/bin/env bash
# Build an external module without modifying the kernel source or installing it.
set -euo pipefail
[[ $# == 2 ]] || { echo "Usage: bash build-module.sh HEADERS MODULE_DIRECTORY" >&2; exit 2; }
headers=$(realpath "$1")
work=$(realpath "$2")
test -f "$headers/Makefile"
test -s "$headers/Module.symvers"
test -f "$work/Kbuild"
prefix=${CROSS_COMPILE:-/opt/toolchains/arm-gnu-toolchain-14.2.rel1-aarch64-aarch64-none-linux-gnu/bin/aarch64-none-linux-gnu-}
cc=${CC:-${prefix}gcc}
command -v "$cc" >/dev/null
[[ "$("$cc" -dumpmachine)" == aarch64* ]]
"$cc" --version
printf "int probe(void) { return 0; }\n" | "$cc" -fmin-function-alignment=8 -x c -fsyntax-only -
hostcc=${HOSTCC:-gcc}
args=(-C "$headers" M="$work" ARCH=arm64 CROSS_COMPILE="$prefix" CC="$cc" HOSTCC="$hostcc")
release=$(make -s "${args[@]}" kernelrelease)
test -n "$release"
if [[ -f "$work/required-symbols.txt" ]]; then
    while IFS= read -r symbol; do
        [[ -z "$symbol" || "$symbol" == \#* ]] && continue
        awk -v symbol="$symbol" '$2 == symbol {found=1} END {exit !found}' "$headers/Module.symvers" ||
            { echo "Missing kernel export: $symbol" >&2; exit 1; }
    done < "$work/required-symbols.txt"
fi
make "${args[@]}" modules
shopt -s nullglob
modules=("$work"/*.ko)
(( ${#modules[@]} > 0 ))
for module in "${modules[@]}"; do
    vermagic=$(modinfo -F vermagic "$module")
    [[ "${vermagic%% *}" == "$release" ]]
    readelf -h "$module" | grep -q 'AArch64'
    printf 'Validated %s for %s\n' "$module" "$release"
done
