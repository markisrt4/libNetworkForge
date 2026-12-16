#!/usr/bin/env bash
# Install VPN deployment assets without activating networking.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
if [[ $(id -u) != 0 ]]; then
    echo "Run as root from a trusted checkout." >&2
    exit 1
fi
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
bash "$source_dir/deploy/install-dependencies.sh" --check
command -v systemd-analyze >/dev/null || {
    echo "Missing dependency: systemd-analyze" >&2
    exit 1
}
unit=/etc/systemd/system/networkforge-vpn.service
guard_unit=/etc/systemd/system/networkforge-vpn-guard.service
source_guard="$source_dir/deploy/systemd/networkforge-vpn-guard.service"
env_file=/etc/networkforge/vpn-service.env
source_unit="$source_dir/deploy/systemd/networkforge-vpn.service"
if [[ -L "$unit" || ( -e "$unit" && ! -f "$unit" ) ]]; then
    echo "Unsafe existing VPN service path." >&2
    exit 1
fi
if [[ -e "$unit" ]] && ! cmp -s "$source_unit" "$unit"; then
    echo "Existing VPN service differs; review manually." >&2
    exit 1
fi
if [[ -L "$guard_unit" || ( -e "$guard_unit" && ! -f "$guard_unit" ) ]]; then
    echo "Unsafe existing guard service path." >&2
    exit 1
fi
if [[ -e "$guard_unit" ]] && ! cmp -s "$source_guard" "$guard_unit"; then
    echo "Existing guard service differs; review manually." >&2
    exit 1
fi
if [[ -L "$env_file" || ( -e "$env_file" && ! -f "$env_file" ) ]]; then
    echo "Unsafe existing VPN environment path." >&2
    exit 1
fi
if [[ -e "$env_file" && $(stat -c '%u:%a' "$env_file") != 0:600 ]]; then
    echo "Existing VPN environment must be root-owned and mode 0600." >&2
    exit 1
fi
for service in networkforge-router.service networkforge-vpn.service; do
    if systemctl is-active --quiet "$service"; then
        echo "Stop $service before deployment." >&2
        exit 1
    fi
done
bash "$source_dir/deploy/renegade/install.sh"
umask 077
if [[ ! -e "$env_file" ]]; then
    install -m 0600 "$source_dir/deploy/systemd/vpn-service.env.example" "$env_file"
fi
if [[ ! -e "$unit" ]]; then
    install -m 0644 "$source_unit" "$unit"
fi
if [[ ! -e "$guard_unit" ]]; then
    install -m 0644 "$source_guard" "$guard_unit"
fi
install -d -m 0755 /etc/NetworkManager/dnsmasq-shared.d
echo "Verifying installed VPN and boot guard services..."
systemd-analyze verify "$guard_unit" "$unit"
systemctl daemon-reload
echo "VPN deployment prepared; no VPN profile installed or service enabled."
echo "Configure private WireGuard credentials and VPN environment before provisioning."
