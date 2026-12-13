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

# Exercise the actual trial preprocessor guard independently of target headers.
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
mkdir -p "$work/linux" "$work/include/config"
printf '#define MODULE_INFO(tag, value) const char *tag = value\n' > "$work/linux/module.h"
trial_check() {
    cc -x c -fsyntax-only -I"$work" "$@" "$here/scc-check.h"
}
trial_flags=(-DCONFIG_CONCURRENT_MODE -DCONFIG_IFACE_NUMBER=2)
trial_check "${trial_flags[@]}"
reject trial_check -DCONFIG_IFACE_NUMBER=2
reject trial_check -DCONFIG_CONCURRENT_MODE -DCONFIG_IFACE_NUMBER=1
reject trial_check "${trial_flags[@]}" -DCONFIG_MCC_MODE
reject trial_check "${trial_flags[@]}" -DCONFIG_DBCC_SUPPORT

printf 'CONFIG_MODVERSIONS=y\n' > "$work/include/config/auto.conf"
printf '0xabc sample_symbol\n' > "$work/Module.symvers"
modprobe() {
    [[ "$1" == --show-modversions ]] || return 2
    echo "0xABC ${symbol:-sample_symbol}"
}
export -f modprobe
bash "$here/check-symbols.sh" "$work" mock.ko
symbol=unknown reject bash "$here/check-symbols.sh" "$work" mock.ko
printf '0x123 sample_symbol\n' > "$work/Module.symvers"
reject bash "$here/check-symbols.sh" "$work" mock.ko
echo "Trial guard and symbol validation cases passed"

# Run the isolated build path with synthetic native tools and a disposable tree.
fixture="$work/lab"
mkdir -p "$fixture/src/os_dep/linux" "$fixture/headers/include/config" \
    "$fixture/headers/scripts/"{basic,mod} "$fixture/bin" "$fixture/tmp"
printf '%s\n' "$release" > "$fixture/headers/include/config/kernel.release"
echo CONFIG_USB=y > "$fixture/headers/include/config/auto.conf"
echo synthetic > "$fixture/headers/Module.symvers"
touch "$fixture/headers/scripts/basic/fixdep" "$fixture/headers/scripts/mod/modpost"
chmod +x "$fixture/headers/scripts/basic/fixdep" "$fixture/headers/scripts/mod/modpost"
touch "$fixture/src/os_dep/linux/ioctl_cfg80211.c"
cat > "$fixture/src/Makefile" <<'EOF_MAKE'
all:
	@test "$(CONFIG_CONCURRENT_MODE)" = y
	@test "$(CONFIG_MCC_MODE)" = n
	@grep -q networkforge_trial os_dep/linux/ioctl_cfg80211.c
	@echo synthetic > 8852cu.ko
EOF_MAKE
sed -e "s|^here=.*|here='$here'|" -e "s|^    tree=.*|    tree='$fixture/headers'|" \
    -e "s|^    src=.*|    src='$fixture/src'|" -e 's/\$EUID != 0/1 != 0/' \
    "$here/scc.sh" > "$fixture/build.sh"
(
    uname() { if [[ $1 == -r ]]; then echo "${reported_vermagic%% *}"; else echo aarch64; fi; }
    dpkg-query() { echo 1.19.22-103b4; }
    trial_compiler() { echo aarch64-linux-gnu; }
    modinfo() {
        case "${2:-}" in
            vermagic) echo "$reported_vermagic" ;;
            name) echo 8852cu ;;
            alias) echo "$reported_alias" ;;
            networkforge_trial) echo "$marker" ;;
            '') echo 'synthetic driver' ;;
            *) return 2 ;;
        esac
    }
    export -f uname dpkg-query trial_compiler modinfo
    export TMPDIR="$fixture/tmp" CC=trial_compiler HOSTCC=trial_compiler release
    export marker=scc2
    bash "$fixture/build.sh" build
    test ! -s "$fixture/src/os_dep/linux/ioctl_cfg80211.c"
    (cd "$fixture"/tmp/impact-scc.*/result && sha256sum -c SHA256SUMS)
    marker=missing reject bash "$fixture/build.sh" build
)
echo 'Isolated trial build fixture passed'
