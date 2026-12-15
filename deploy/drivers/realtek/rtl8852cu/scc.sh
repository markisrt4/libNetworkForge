#!/usr/bin/env bash
# On-target lab build. Live tests require explicit trial and independent SSH.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source "$here/../../common/external-module.sh"

inspect_radio() {
    local base=/proc/net/rtl8852cu
    uname -r
    dkms status
    lsusb -t
    modinfo -F version 8852cu
    if [[ -r /sys/module/8852cu/srcversion ]]; then
        printf 'Loaded source version: '
        cat /sys/module/8852cu/srcversion
    fi
    grep -E 'CONFIG_(CONCURRENT_MODE|IFACE_NUMBER|MCC_MODE|DBCC_SUPPORT)' "$base/drv_cfg"
    printf 'USB switch setting: '
    cat /sys/module/8852cu/parameters/rtw_switch_usb_mode
    iw dev | grep -E 'phy#|Interface |type |channel '
    journalctl -k -b -o short-monotonic --no-pager |
        awk '/phl_role.c:1975/ && !seen {trace=1; seen=1}
             trace {print; if (/end trace/ || ++lines >= 65) trace=0}
             !trace && /usb .*: (new .*speed|new SuperSpeed|reset |USB disconnect|device firmware changed)|phl_role.c:1975|usb_reset_device|usb_queue_reset_device|hub_event|usb_reset_and_verify_device|Workqueue:|role_stop failed|over-current|under-voltage/ {print}
             /phl_role.c:1975/ {warnings++}
             /reset SuperSpeed/ {resets++}
             END {printf "Boot totals across all USB devices: %d SuperSpeed resets, %d role warnings\n", resets, warnings}'
}

build_trial() {
    local release tree compiler host src work output module version
    release=$(uname -r)
    foundation_release "$release"
    [[ $(uname -m) == aarch64 && $EUID != 0 ]] ||
        { echo "Build as an unprivileged user on the ARM64 target." >&2; return 1; }
    tree=$(realpath -e "/lib/modules/$release/build")
    src=/usr/src/rtl8852cu-1.19.22
    compiler=${CC:-gcc-14}
    if [[ -z ${CC:-} ]] && ! command -v gcc-14 >/dev/null; then
        compiler=/opt/toolchains/arm-gnu-toolchain-14.2.rel1-aarch64-aarch64-none-linux-gnu/bin/aarch64-none-linux-gnu-gcc
    fi
    host=${HOSTCC:-gcc-12}
    for tool in "$compiler" "$host" make modinfo modprobe readelf dpkg-query sha256sum; do
        command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; return 1; }
    done
    [[ $("$compiler" -dumpmachine) == aarch64* && $("$host" -dumpmachine) == aarch64* ]]
    printf 'int probe;\n' | "$compiler" -fmin-function-alignment=8 -x c -fsyntax-only -
    [[ $(cat "$tree/include/config/kernel.release") == "$release" &&
       -s $tree/Module.symvers && -s $tree/include/config/auto.conf &&
       -x $tree/scripts/mod/modpost && -x $tree/scripts/basic/fixdep ]] ||
        { echo "Matching prepared headers required" >&2; return 1; }
    version=$(dpkg-query -W -f='${Version}' rtl8852cu-dkms)
    [[ $version == 1.19.22-103b4 && -f $src/Makefile ]] ||
        { echo "Expected installed rtl8852cu-dkms 1.19.22-103b4" >&2; return 1; }
    [[ -z $(find "$src" -type l -print -quit) ]] ||
        { echo "Review source symlinks before copying" >&2; return 1; }
    work=$(mktemp -d "${TMPDIR:-/tmp}/impact-scc.XXXXXXXX")
    work=$(realpath "$work")
    output=$work/result
    printf 'Private trial directory: %s\n' "$work"
    mkdir "$output"
    cp -R "$src" "$work/source"
    cd "$work/source"
    [[ -f os_dep/linux/ioctl_cfg80211.c ]]
    printf '\n' >> os_dep/linux/ioctl_cfg80211.c
    cat "$here/scc-check.h" >> os_dep/linux/ioctl_cfg80211.c
    make -j2 all KVER="$release" KSRC="$tree" ARCH=arm64 CC="$compiler" HOSTCC="$host" \
        CONFIG_CONCURRENT_MODE=y CONFIG_MCC_MODE=n 2>&1 | tee "$output/build.log"
    module=$PWD/8852cu.ko
    validate_external_module "$module" "$release" 8852cu 'usb:v0BDApC832d*dc*dsc*dp*icFFiscFFipFFin*'
    [[ $(modinfo -F networkforge_trial "$module") == scc2 ]] ||
        { echo "Missing compiled single-channel marker" >&2; return 1; }
    bash "$here/check-symbols.sh" "$tree" "$module"
    {
        printf 'kernel=%s\ndkms=%s\n' "$release" "$version"
        "$compiler" --version
        sha256sum "$src/Makefile" "$tree/Module.symvers" "$here/scc-check.h"
        modinfo "$module"
    } > "$output/manifest.txt"
    install -m 0600 "$module" "$output/8852cu-scc-trial.ko"
    cd "$output"
    sha256sum 8852cu-scc-trial.ko manifest.txt build.log > SHA256SUMS
    echo "Validated trial build only. No running or installed module changed."
}

case "${1:-plan}" in
    plan) echo 'Inspect startup with inspect or compile a private two-interface trial with build. For SSH on eth0 use wired-preflight before wired-trial.' ;;
    inspect) inspect_radio ;;
    report)
        [[ $# == 2 && $2 =~ ^[0-9]{10}$ ]] || { echo "Supply start time as Unix seconds" >&2; exit 2; }
        journalctl -k -b --since="@$2" --no-pager -o cat |
            /usr/bin/python3 -I "$here/scc_lab.py"
        ;;
    build) build_trial ;;
    wired-preflight|wired-trial) exec /usr/bin/python3 -I "$here/trial.py" "$@" ;;
    preflight|trial) [[ $# == 2 ]] || { echo "Supply SSH_CONNECTION as one argument" >&2; exit 2; }; exec /usr/bin/python3 -I "$here/trial.py" "$1" "$2" ;;
    status|rollback) exec /usr/bin/python3 -I "$here/trial.py" "$1" ;;
    *) echo "Usage: $0 plan|inspect|report|build|preflight|trial|wired-preflight|wired-trial|status|rollback" >&2; exit 2 ;;
esac
