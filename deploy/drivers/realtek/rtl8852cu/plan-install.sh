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
signing_required=false
if [[ -r /sys/module/module/parameters/sig_enforce ]] &&
   grep -Fixq Y /sys/module/module/parameters/sig_enforce; then
    signing_required=true
fi
if [[ -r /sys/kernel/security/lockdown ]] &&
   grep -Eq '\[(integrity|confidentiality)\]' /sys/kernel/security/lockdown; then
    signing_required=true
fi
if [[ "$signing_required" == true && -z "$(modinfo -F signer "$module")" ]]; then
    echo 'The kernel requires module signing, but no signer was found' >&2
    exit 1
fi
printf 'Package: %s\nKernel: %s\nModule: %s\n' "$package" "$release" "$module_path"
printf 'Review signing and package control scripts before installation.\n'
printf 'Install: sudo bash %q %q %q\n' \
    "$(realpath "$(dirname "${BASH_SOURCE[0]}")/install-package.sh")" "$deb" "${2,,}"
printf 'Activate after validation: sudo modprobe 8852cu\n'
printf 'Undo package installation: sudo dpkg --purge %q\n' "$package"
