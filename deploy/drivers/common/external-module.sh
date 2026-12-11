#!/usr/bin/env bash
# Shared foundation ABI and module checks. Source from a Bash entry point.

foundation_release() {
    case "$1" in
        6.12.73-forge-foundation-r1|6.12.73-forge-foundation-r2) return 0 ;;
        *) printf 'Unsupported foundation release: %s\n' "$1" >&2; return 1 ;;
    esac
}

validate_external_module() {
    local module="$1" release="$2" name="$3" required_alias="${4:-}"
    local header vermagic aliases
    header="$(LC_ALL=C readelf -h "$module")" || return
    grep -qE 'Class:[[:space:]]+ELF64$' <<< "$header" &&
        grep -qE 'Machine:[[:space:]]+AArch64$' <<< "$header" ||
        { echo 'Expected an ARM64 ELF module' >&2; return 1; }
    vermagic="$(modinfo -F vermagic "$module")" || return
    [[ "${vermagic%% *}" == "$release" ]] ||
        { echo 'Module kernel release mismatch' >&2; return 1; }
    [[ "$(modinfo -F name "$module")" == "$name" ]] ||
        { echo 'Module name mismatch' >&2; return 1; }
    if [[ -n "$required_alias" ]]; then
        aliases="$(modinfo -F alias "$module")" || return
        grep -Fixq -- "$required_alias" <<< "$aliases" ||
            { echo 'Required module alias missing' >&2; return 1; }
    fi
}

module_install_preflight() {
    local release="$1" module="$2" tree="/lib/modules/$1" existing status builtin
    [[ "$(uname -r)" == "$release" && "$(uname -m)" == aarch64 && -d "$tree" ]] ||
        { echo 'Installation requires the matching running ARM64 kernel' >&2; return 1; }
    [[ ! -d "/sys/module/$module" ]] ||
        { echo 'Module is already loaded' >&2; return 1; }
    existing="$(find "$tree" \( -type f -o -type l \) \( -name "$module.ko" -o -name "$module.ko.*" \) -print)" ||
        return
    [[ -z "$existing" ]] ||
        { printf 'Existing module paths:\n%s\n' "$existing" >&2; return 1; }
    if [[ -r "$tree/modules.builtin" ]]; then
        builtin="$(cat "$tree/modules.builtin")" || return
        if grep -Fq "/$module.ko" <<< "$builtin"; then
            echo 'Module is built into the kernel' >&2
            return 1
        fi
    fi
    if command -v dkms >/dev/null; then
        status="$(dkms status)" || return
        if grep -Ei '(^|[[:space:]])(rtl)?8852cu([/,[:space:]]|$)' <<< "$status"; then
            echo 'Existing DKMS registration requires review' >&2
            return 1
        fi
    fi
    [[ ! -e /var/lib/dkms/rtl8852cu && ! -e /var/lib/dkms/8852cu ]] ||
        { echo 'Existing DKMS state requires review' >&2; return 1; }
}
