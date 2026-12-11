#!/usr/bin/env bash
set -euo pipefail
packages="$(realpath "$1")"
driver="$(realpath "$2")"
output="$(realpath -m "$3")"
test "$(uname -m)" = aarch64
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$output"
(
    cd "$packages"
    sha256sum -c SHA256SUMS
)
shopt -s nullglob
headers=("$packages"/linux-headers-*-forge-foundation-*_arm64.deb)
test "${#headers[@]}" -eq 1
test "$(dpkg-deb -f "${headers[0]}" Architecture)" = arm64
dpkg-deb -x "${headers[0]}" "$work/headers"
trees=("$work"/headers/usr/src/linux-headers-*-forge-foundation-*)
test "${#trees[@]}" -eq 1
tree="${trees[0]}"
release="$(cat "$tree/include/config/kernel.release")"
[[ "$release" =~ ^6\.12\.73-forge-foundation-r[12]$ ]]
test -s "$tree/Module.symvers"
test "$(dpkg-deb -f "$driver" Package)" = rtl8852cu-dkms
test "$(dpkg-deb -f "$driver" Version)" = 1.19.22-103b4
dpkg-deb -x "$driver" "$work/driver"
source="$work/driver/usr/src/rtl8852cu-1.19.22"
test -f "$source/Makefile"
make -C "$source" -j2 all ARCH=arm64 KVER="$release" KSRC="$tree" CC=gcc-14 HOSTCC=gcc-14 CROSS_COMPILE= 2>&1 | tee "$output/build.log"
module="$source/8852cu.ko"
test -s "$module"
readelf -h "$module" | grep -E 'Machine:.*AArch64'
test "$(modinfo -F vermagic "$module" | cut -d' ' -f1)" = "$release"
modinfo -F alias "$module" | grep -i 'v0BDApC832'
install -m 0644 "$module" "$output/8852cu.ko"
{
    printf 'kernel_release=%s\n' "$release"
    printf 'driver_version=%s\n' "$(dpkg-deb -f "$driver" Version)"
    printf 'driver_sha256=%s\n' "$(sha256sum "$driver" | cut -d' ' -f1)"
    printf 'headers_sha256=%s\n' "$(sha256sum "${headers[0]}" | cut -d' ' -f1)"
    gcc-14 --version
    modinfo "$module"
} > "$output/manifest.txt"
(
    cd "$output"
    sha256sum 8852cu.ko manifest.txt build.log > SHA256SUMS
)
