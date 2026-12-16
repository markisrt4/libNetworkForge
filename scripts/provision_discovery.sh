#!/usr/bin/env bash
# Repository-native dependencies only. Common setup belongs to Forge CI.
set -euo pipefail
mode=${1:---check}
if [[ $# -gt 1 || ( $mode != --check && $mode != --install ) ]]; then
    echo "Usage: bash scripts/provision_discovery.sh [--check|--install]" >&2
    exit 2
fi

tools=(ip ping dig nmap)
packages=(iproute2 iputils-ping dnsutils nmap)
if [[ -n ${TERMUX_VERSION:-} || ${PREFIX:-} == */com.termux/files/usr ]]; then
    installer=(pkg install -y)
    packages[1]="" # Android provides ping, when permitted.
else
    installer=(apt-get install -y)
fi

check_discovery_tools() {
    missing=()
    local index tool
    unavailable=0
    for index in "${!tools[@]}"; do
        tool=${tools[index]}
        if command -v "$tool" >/dev/null; then
            printf 'available %s\n' "$tool"
        elif [[ -n ${packages[index]} ]]; then
            missing+=("${packages[index]}")
            printf 'missing %s (%s)\n' "$tool" "${packages[index]}"
        else
            echo "missing Android ping (check system availability)"
            unavailable=1
        fi
    done
    (( ${#missing[@]} == 0 && unavailable == 0 ))
}

if check_discovery_tools; then exit 0; fi
if [[ $mode == --check || ${#missing[@]} == 0 ]]; then exit 1; fi
if [[ ${installer[0]} == apt-get ]]; then
    if ! grep -Eq '^ID="?(debian|ubuntu)"?$' /etc/os-release; then
        echo "Unsupported distribution for automatic installation" >&2
        exit 2
    fi
fi
"${installer[@]}" "${missing[@]}"
check_discovery_tools
