#!/usr/bin/env bash
# Check runtime tools and install only missing Debian-family packages.
set -euo pipefail

export PATH=/usr/sbin:/usr/bin:/sbin:/bin
mode=${1:---check}
if [[ $# -gt 1 || ( "$mode" != --check && "$mode" != --install ) ]]; then
    echo "Usage: bash deploy/install-dependencies.sh [--check|--install]" >&2
    exit 2
fi
if [[ $(uname -s) != Linux ]] || ! command -v apt-get >/dev/null; then
    echo "A Debian-family Linux host with apt-get is required." >&2
    exit 2
fi

declare -a missing=()
check_dependencies() {
    missing=()
    local entry tool package
    for entry in python3:python3 nmcli:network-manager ip:iproute2 \
        nft:nftables wg:wireguard-tools dnsmasq:dnsmasq-base \
        ping:iputils-ping sysctl:procps modprobe:kmod iw:iw ethtool:ethtool lsusb:usbutils; do
        tool=${entry%%:*}
        package=${entry#*:}
        if command -v "$tool" >/dev/null; then
            printf 'OK      %s\n' "$tool"
        else
            printf 'MISSING %s (%s)\n' "$tool" "$package"
            missing+=("$package")
        fi
    done
    if ! python3 -c 'import venv, ensurepip' >/dev/null 2>&1; then
        missing+=(python3-venv)
    fi
}

check_dependencies
if (( ${#missing[@]} )); then
    if [[ "$mode" == --check ]]; then
        printf 'Missing packages: %s\n' "${missing[*]}"
        exit 1
    fi
    if [[ $(id -u) != 0 ]]; then
        echo "Run --install as root from a trusted checkout." >&2
        exit 1
    fi
    echo "Package installation may start services or change network management."
    echo "Use a local console or independent management connection."
    apt-get update
    apt-get install --no-install-recommends "${missing[@]}"
    check_dependencies
    if (( ${#missing[@]} )); then
        echo "Dependency verification failed." >&2
        exit 1
    fi
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || {
    echo "Python 3.11 or newer is required." >&2
    exit 1
}
echo "All required userspace dependencies are available."
echo "Kernel WireGuard, nftables and wireless capabilities require separate validation."
