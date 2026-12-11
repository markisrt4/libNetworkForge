#!/usr/bin/env bash
# Explicit hardware installation; does not unload modules or reboot.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
source "$root/common/verified-artifact.sh"
source "$root/common/kernel-headers.sh"
source "$root/common/regulatory.sh"
if [[ ${1:-} == --plan ]]; then
    echo "Verify pinned artifacts; install isolated GCC; repair modpost if needed."
    echo "Register DKMS, install AP options, select signed regulatory database."
    echo "No live module reload or reboot."
    exit 0
fi
[[ $# == 5 && $(id -u) == 0 ]] || {
    echo "Usage: install.sh GCC_ARCHIVE GCC_SHA256 DRIVER_DEB DRIVER_SHA256 COUNTRY" >&2
    exit 2
}
archive=$1
deb=$3
country=$5
[[ "$country" =~ ^[A-Z]{2}$ ]]
[[ $(uname -m) == aarch64 ]]
kver=$(uname -r)
[[ "$kver" == 6.12.73-g6b2d05eda916 ]] || {
    echo "Kernel not yet certified for this recipe." >&2
    exit 1
}
kdir=$(readlink -f "/lib/modules/$kver/build")
[[ -d "$kdir/scripts/mod" ]]
for cmd in dkms dpkg dpkg-deb gcc-12 make bc iw update-alternatives flock lsusb; do
    command -v "$cmd" >/dev/null
done
verify_artifact "$archive" "$2"
verify_artifact "$deb" "$4"
[[ $(dpkg-deb -f "$deb" Package) == rtl8852cu-dkms ]]
[[ $(dpkg-deb -f "$deb" Version) == 1.19.22-103b4 ]]
lsusb -d 0bda:c832 >/dev/null || lsusb -d 0bda:1a2b >/dev/null
exec 9>/run/lock/networkforge-hardware.lock
flock -n 9
toolchain=arm-gnu-toolchain-14.2.rel1-aarch64-aarch64-none-linux-gnu
gcc="/opt/toolchains/$toolchain/bin/aarch64-none-linux-gnu-gcc"
if [[ ! -x "$gcc" ]]; then
    install -d -m 0755 /opt/toolchains
    tar -xJf "$archive" -C /opt/toolchains --no-same-owner
fi
printf 'int x;\n' | "$gcc" -fmin-function-alignment=8 -x c -fsyntax-only -
repair_modpost "$kdir"
override="/etc/dkms/rtl8852cu-1.19.22-$kver-aarch64.conf"
options=/etc/modprobe.d/networkforge-8852cu.conf
work=$(mktemp -d "${TMPDIR:-/tmp}/networkforge-driver.XXXXXX")
trap 'rm -rf "$work"' EXIT
printf 'MAKE[0]="env CC=%s MAKEFLAGS=CC=%s arch=aarch64 kernelver=%s ./driverctl make all"\n' "$gcc" "$gcc" "$kver" > "$work/override"
printf 'options 8852cu rtw_switch_usb_mode=1 rtw_he_enable=2 rtw_vht_enable=2 rtw_country_code=%s\n' "$country" > "$work/options"
for pair in override options; do
    destination=${!pair}
    if [[ -e "$destination" || -L "$destination" ]]; then
        cmp -s "$work/$pair" "$destination" || {
            echo "Conflicting configuration: $destination" >&2
            exit 1
        }
    fi
done
install -m 0644 "$work/override" "$override"
backup="/var/backups/networkforge/$kver"
install -d -m 0700 "$backup"
module=/var/lib/dkms/rtl8852cu/1.19.22/build/8852cu.ko
if [[ -s "$module" && ! -e "$backup/8852cu.ko" ]]; then
    install -m 0644 "$module" "$backup/8852cu.ko"
fi
if [[ $(dpkg-query -W -f='${Version}' rtl8852cu-dkms 2>/dev/null || true) != 1.19.22-103b4 ]]; then
    dpkg --unpack "$deb"
fi
if ! dkms status -m rtl8852cu -v 1.19.22 | grep -F "$kver, aarch64: installed"; then
    if ! dkms status -m rtl8852cu -v 1.19.22 | grep -q '^rtl8852cu/1.19.22'; then
        dkms add -m rtl8852cu -v 1.19.22
    fi
    dkms build -m rtl8852cu -v 1.19.22 -k "$kver"
    dkms install -m rtl8852cu -v 1.19.22 -k "$kver"
fi
dpkg --configure rtl8852cu-dkms
[[ $(modinfo -F vermagic 8852cu) == "$kver "* ]]
# Vendor options may conflict: require explicit review instead of overriding.
if modprobe -c | grep '^options 8852cu ' | grep -vFx "$(cat "$work/options")"; then
    echo "Review conflicting vendor options in /etc/modprobe.d before continuing." >&2
    exit 1
fi
install -m 0644 "$work/options" "$options"
configure_regulatory "$country"
echo "Driver installed. Verify configuration before reboot; no hotspot started."
