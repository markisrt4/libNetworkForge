#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../common/external-module.sh"

release=6.12.73-forge-foundation-r1
machine=AArch64
reported_vermagic="$release SMP mod_unload aarch64"
module_name=8852cu
alias='usb:v0BDApC832d*dc*dsc*dp*icFFiscFFipFFin*'
reported_alias="$alias"

readelf() {
    printf '  Class: ELF64\n  Machine: %s\n' "$machine"
}

modinfo() {
    case "$2" in
        vermagic) printf '%s\n' "$reported_vermagic" ;;
        name) printf '%s\n' "$module_name" ;;
        alias) printf '%s\n' "$reported_alias" ;;
        *) return 2 ;;
    esac
}

reject() {
    if "$@"; then
        echo "Unexpected success: $*" >&2
        return 1
    fi
}

foundation_release "$release"
foundation_release 6.12.73-forge-foundation-r2
reject foundation_release 6.12.73-forge-foundation-r3
validate_external_module mock.ko "$release" 8852cu "$alias"
machine=x86-64 reject validate_external_module mock.ko "$release" 8852cu "$alias"
reported_vermagic="${release}-other" reject validate_external_module mock.ko "$release" 8852cu "$alias"
module_name=other reject validate_external_module mock.ko "$release" 8852cu "$alias"
reported_alias=usb:v0BDApC832 reject validate_external_module mock.ko "$release" 8852cu "$alias"
echo 'External module validation cases passed'

# Package a synthetic module with mock metadata tools. Never install it.
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
export machine reported_vermagic module_name reported_alias
export -f readelf modinfo
printf 'synthetic module\n' > "$work/8852cu.ko"
printf 'manifest\n' > "$work/manifest.txt"
printf '{}\n' > "$work/manifest.json"
printf 'build log\n' > "$work/build.log"
(
    cd "$work"
    sha256sum 8852cu.ko manifest.txt manifest.json build.log > SHA256SUMS
)
bash "$(dirname "${BASH_SOURCE[0]}")/package.sh" "$work"
deb="$work/rtl8852cu-${release}_1.19.22-103b4+forge1_arm64.deb"
test "$(dpkg-deb -f "$deb" Package)" = "rtl8852cu-$release"
test "$(dpkg-deb -f "$deb" Architecture)" = arm64
dpkg-deb -x "$deb" "$work/payload"
cmp "$work/8852cu.ko" "$work/payload/lib/modules/$release/updates/forge/8852cu.ko"
dpkg-deb -e "$deb" "$work/control"
test -x "$work/control/preinst"
bash -n "$work/control/preinst"
(
    cd "$work"
    sha256sum -c SHA256SUMS
)
echo 'Debian package fixture passed'

# A checksum failure must occur before touching the host's module state.
plan="$(dirname "${BASH_SOURCE[0]}")/plan-install.sh"
if bash "$plan" "$deb" "$(printf '%064d' 0)" > "$work/plan.log" 2>&1; then
    echo 'Install planner accepted an incorrect package digest' >&2
    exit 1
fi
grep -Fxq 'Package checksum mismatch' "$work/plan.log"
echo 'Install planner checksum rejection passed'

source "$(dirname "${BASH_SOURCE[0]}")/install-package.sh"
mock_installed=1.0
purged=
dpkg-query() {
    [[ -n "$mock_installed" ]] || return 1
    printf '%s' "$mock_installed"
}
dpkg() {
    [[ "$1" == --purge ]] || return 2
    purged="$2"
}
rollback_installation test-package 1.0
[[ "$purged" == test-package ]]
purged=
mock_installed=2.0 reject rollback_installation test-package 1.0
[[ -z "$purged" ]]
mock_installed= rollback_installation test-package 1.0
[[ -z "$purged" ]]
echo 'Rollback ownership cases passed'
