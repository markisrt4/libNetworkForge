#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../common/external-module.sh"
if [[ "$#" != 5 ]]; then
    echo "Usage: $0 FOUNDATION_ARTIFACTS DRIVER.deb OUTPUT KERNEL_RELEASE DRIVER_SHA256" >&2
    exit 2
fi
foundation_release "$4"
[[ "$5" =~ ^[a-fA-F0-9]{64}$ ]]
packages="$(realpath "$1")"
driver="$(realpath "$2")"
output="$(realpath -m "$3")"
driver_hash="$(sha256sum < "$driver")"
[[ "${driver_hash%% *}" == "${5,,}" ]] || { echo 'Driver checksum mismatch' >&2; exit 1; }
test "$(uname -m)" = aarch64
cross_compile="${CROSS_COMPILE:-}"
compiler="${CC:-${cross_compile}gcc-14}"
host_compiler="${HOSTCC:-gcc-14}"
command -v "$compiler" >/dev/null
command -v "$host_compiler" >/dev/null
[[ "$("$compiler" -dumpmachine)" == aarch64* ]] ||
    { echo 'Target compiler must emit AArch64 code' >&2; exit 1; }
[[ "$("$host_compiler" -dumpmachine)" == aarch64* ]] ||
    { echo 'Host compiler must emit native AArch64 code' >&2; exit 1; }
printf 'int probe(void) { return 0; }\n' |
    "$compiler" -fmin-function-alignment=8 -x c -fsyntax-only -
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
test "$release" = "$4" || { echo 'Foundation artifact release mismatch' >&2; exit 1; }
test -s "$tree/Module.symvers"
if [[ "${FORGE_REPAIR_HEADER_TOOLS:-0}" == 1 ]]; then
    HOSTCC="$host_compiler" bash "$(dirname "${BASH_SOURCE[0]}")/../../common/repair-header-tools.sh" "$tree"
fi
kbuild=(ARCH=arm64 CC="$compiler" HOSTCC="$host_compiler" CROSS_COMPILE="$cross_compile")
for host_tool in scripts/basic/fixdep scripts/mod/modpost; do
    dependencies="$(LC_ALL=C ldd -v "$tree/$host_tool" 2>&1)" ||
        { printf 'Incompatible Kbuild utility %s:\n%s\n' "$host_tool" "$dependencies" >&2; exit 1; }
    if grep -q 'not found' <<< "$dependencies"; then
        printf 'Missing runtime dependency for %s:\n%s\n' "$host_tool" "$dependencies" >&2
        exit 1
    fi
done
test "$(make -s -C "$tree" "${kbuild[@]}" kernelrelease)" = "$release"
test "$(dpkg-deb -f "$driver" Package)" = rtl8852cu-dkms
test "$(dpkg-deb -f "$driver" Version)" = 1.19.22-103b4
dpkg-deb -x "$driver" "$work/driver"
source="$work/driver/usr/src/rtl8852cu-1.19.22"
test -f "$source/Makefile"
make -C "$source" -j2 all KVER="$release" KSRC="$tree" "${kbuild[@]}" 2>&1 | tee "$output/build.log"
module="$source/8852cu.ko"
test -s "$module"
validate_external_module "$module" "$release" 8852cu \
    'usb:v0BDApC832d*dc*dsc*dp*icFFiscFFipFFin*'
install -m 0644 "$module" "$output/8852cu.ko"
if grep -qx 'CONFIG_MODVERSIONS=y' "$tree/include/config/auto.conf"; then
    modprobe --show-modversions "$module" > "$work/imports"
    test -s "$work/imports"
    awk '
        NR == FNR { versions[$2] = tolower($1); next }
        versions[$2] != tolower($1) {
            print "Kernel symbol CRC mismatch or unknown import: " $2 > "/dev/stderr"
            failed = 1
        }
        END { exit failed }
    ' "$tree/Module.symvers" "$work/imports"
fi
{
    printf 'kernel_release=%s\n' "$release"
    printf 'driver_version=%s\n' "$(dpkg-deb -f "$driver" Version)"
    printf 'driver_sha256=%s\n' "$(sha256sum "$driver" | cut -d' ' -f1)"
    printf 'headers_sha256=%s\n' "$(sha256sum "${headers[0]}" | cut -d' ' -f1)"
    printf 'symvers_sha256=%s\n' "$(sha256sum "$tree/Module.symvers" | cut -d' ' -f1)"
    "$compiler" --version
    modinfo "$module"
} > "$output/manifest.txt"
(
    cd "$output"
    python3 - "$release" "$driver" "${headers[0]}" "$tree/Module.symvers" "$compiler" <<'PYTHON'
import hashlib
import json
import os
import subprocess
import sys

def digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def info(field):
    return subprocess.check_output(
        ["modinfo", "-F", field, "./8852cu.ko"], text=True
    ).strip()

release, driver, headers, symvers, compiler = sys.argv[1:]
manifest = {
    "kernel_release": release,
    "module": info("name"),
    "vermagic": info("vermagic"),
    "aliases": info("alias").splitlines(),
    "dependencies": [name for name in info("depends").split(",") if name],
    "signer": info("signer") or None,
    "architecture": "arm64",
    "compiler": subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
    "driver_sha256": digest(driver),
    "headers_sha256": digest(headers),
    "symvers_sha256": digest(symvers),
    "modpost_sha256": digest(os.path.join(os.path.dirname(symvers), "scripts/mod/modpost")),
    "module_sha256": digest("8852cu.ko"),
    "repository": os.environ.get("GITHUB_REPOSITORY"),
    "build_commit": os.environ.get("GITHUB_SHA"),
    "build_run": os.environ.get("GITHUB_RUN_ID"),
    "foundation_run": os.environ.get("FOUNDATION_RUN"),
    "foundation_commit": os.environ.get("FOUNDATION_COMMIT"),
}
with open("manifest.json", "w", encoding="utf-8") as stream:
    json.dump(manifest, stream, indent=2, sort_keys=True)
    stream.write("\n")
PYTHON
    sha256sum 8852cu.ko manifest.txt manifest.json build.log > SHA256SUMS
)
