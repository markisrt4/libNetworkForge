#!/usr/bin/env bash
# Install a verified Forge package without changing active networking.
set -euo pipefail

rollback_installation() {
    local package="$1" version="$2" installed
    installed="$(dpkg-query -W -f='${Version}' "$package" 2>/dev/null)" || return 0
    if [[ "$installed" != "$version" ]]; then
        printf 'Package version changed during installation; inspect %s manually.\n' "$package" >&2
        return 1
    fi
    if [[ -d /sys/module/8852cu ]]; then
        echo 'The module became active; retain the package and arrange console recovery.' >&2
        return 1
    fi
    dpkg --purge "$package"
}

install_package() (
    local deb="$1" digest="$2" script_dir release package version temp expected resolved
    [[ "$EUID" == 0 ]] || { echo 'Installation requires root' >&2; return 1; }
    script_dir="$(dirname "${BASH_SOURCE[0]}")"
    umask 077
    temp="$(mktemp -d)" || return
    trap 'rm -rf -- "$temp"' EXIT
    # Copy first so verification and dpkg consume the same private file.
    install -m 0600 -- "$deb" "$temp/module.deb" || return
    exec 9>/run/lock/networkforge-rtl8852cu.lock || return
    flock -x 9 || return
    bash "$script_dir/plan-install.sh" "$temp/module.deb" "$digest" >/dev/null || return
    release="$(uname -r)" || return
    package="$(dpkg-deb -f "$temp/module.deb" Package)" || return
    version="$(dpkg-deb -f "$temp/module.deb" Version)" || return
    expected="/lib/modules/$release/updates/forge/8852cu.ko"
    if dpkg-query -S "$expected" >/dev/null 2>&1; then
        printf 'Existing package ownership for %s\n' "$expected" >&2
        return 1
    fi
    if dpkg --install "$temp/module.deb" &&
        resolved="$(modinfo -k "$release" -n 8852cu)" &&
        [[ "$(realpath -- "$resolved")" == "$(realpath -- "$expected")" ]] &&
        modprobe --dry-run --verbose 8852cu; then
        printf 'Installed %s. Activate separately with sudo modprobe 8852cu.\n' "$package"
        return 0
    fi
    printf 'Installation or post-install validation failed for %s.\n' "$package" >&2
    rollback_installation "$package" "$version" ||
        printf 'Rollback incomplete. Inspect dpkg --audit and module state.\n' >&2
    return 1
)

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    if [[ "$#" != 2 ]]; then
        echo "Usage: $0 MODULE_PACKAGE.deb TRUSTED_PACKAGE_SHA256" >&2
        exit 2
    fi
    install_package "$@"
fi
