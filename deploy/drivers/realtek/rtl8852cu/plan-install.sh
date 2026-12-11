#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../common/external-module.sh"

if [[ "$#" != 2 ]]; then
    echo "Usage: $0 MODULE_PACKAGE.deb TRUSTED_PACKAGE_SHA256" >&2
    exit 2
fi
deb="$(realpath -- "$1")"
[[ "$2" =~ ^[a-fA-F0-9]{64}$ ]]
actual="$(sha256sum < "$deb")"
[[ "${actual%% *}" == "${2,,}" ]] || { echo 'Package checksum mismatch' >&2; exit 1; }

release="$(uname -r)"
foundation_release "$release"
package="rtl8852cu-$release"
[[ "$(dpkg-deb -f "$deb" Package)" == "$package" ]]
[[ "$(dpkg-deb -f "$deb" Architecture)" == arm64 ]]
if dpkg-query -W "$package" >/dev/null 2>&1; then
    echo 'Package already has a dpkg record; inspect it before proceeding' >&2
    exit 1
fi
module_install_preflight "$release" 8852cu
module_path="./lib/modules/$release/updates/forge/8852cu.ko"
# Inspect just the module payload, without executing package scripts.
module="$(mktemp)"
trap 'rm -f "$module"' EXIT
dpkg-deb --fsys-tarfile "$deb" | tar -xOf - "$module_path" > "$module"
validate_external_module "$module" "$release" 8852cu \
    'usb:v0BDApC832d*dc*dsc*dp*icFFiscFFipFFin*'
printf 'Package: %s\nKernel: %s\nModule: %s\n' "$package" "$release" "$module_path"
printf 'Review signing and package control scripts before installation.\n'
printf 'Install: sudo dpkg -i %q\n' "$deb"
printf 'Activate after validation: sudo modprobe 8852cu\n'
printf 'Undo package installation: sudo dpkg --purge %q\n' "$package"
