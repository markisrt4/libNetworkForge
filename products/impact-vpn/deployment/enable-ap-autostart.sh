#!/usr/bin/env bash
# Enable boot activation of an existing, validated prototype AP.
set -Eeuo pipefail
trap 'echo "AP provisioning failed at line $LINENO: $BASH_COMMAND" >&2' ERR
profile=impact-vpn-ap
case "${1:-plan}" in
    plan|enable) ;;
    *) echo "Usage: $0 {plan|enable}" >&2; exit 2 ;;
esac
uuid="$(nmcli -g connection.uuid connection show "$profile")"
[[ $uuid =~ ^[0-9a-fA-F-]{36}$ ]]
get() { nmcli --escape no -g "$1" connection show uuid "$uuid"; }
[[ $(get 802-11-wireless.mode) == ap ]]
[[ $(get ipv4.method) == shared ]]
[[ $(get ipv4.addresses) == 192.168.50.1/24 ]]
[[ $(get 802-11-wireless-security.key-mgmt) == wpa-psk ]]
[[ $(get 802-11-wireless-security.psk-flags) == 0* ]]
mac="$(get 802-11-wireless.mac-address)"
[[ $mac =~ ^([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}$ ]]
device="$(nmcli --escape no -g GENERAL.DEVICES connection show uuid "$uuid")"
[[ $device =~ ^[[:alnum:]_.-]+$ && $device != -- ]]
[[ $(cat "/sys/class/net/$device/address") == "${mac,,}" ]]
iw dev "$device" info | grep -Eq 'type AP$'
printf 'Profile: %s\nDevice: %s\nAutoconnect: %s\n' "$uuid" "$device" "$(get connection.autoconnect)"
[[ ${1:-plan} == enable ]] || exit 0
[[ $EUID == 0 ]]
[[ ${IMPACT_UNPROTECTED_PROTOTYPE:-} == yes ]] || {
    echo "Explicit approval required: shared-mode forwarding is not VPN protected." >&2
    exit 1
}
systemctl is-enabled --quiet NetworkManager
# Match the configured hardware MAC rather than a volatile interface name.
nmcli connection modify uuid "$uuid" connection.interface-name "" \
    connection.autoconnect yes connection.autoconnect-retries 0 \
    connection.autoconnect-priority 100
[[ $(get connection.autoconnect) == yes ]]
echo "Persistent AP activation configured; reboot acceptance remains required."
