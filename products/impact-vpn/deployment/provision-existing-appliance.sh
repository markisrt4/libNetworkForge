#!/usr/bin/env bash
# Configure an existing, operational prototype appliance.
set -Eeuo pipefail
trap 'echo "Provisioning failed at line $LINENO; inspect completed stages before retrying." >&2' ERR
directory="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
case "${1:-plan}" in
    plan)
        bash "$directory/enable-ap-autostart.sh" plan
        bash "$directory/enable-portal-autostart.sh" plan
        bash "$directory/deploy-portal.sh" plan
        bash "$directory/management.sh" plan
        exit 0 ;;
    install) ;;
    *) echo "Usage: $0 {plan|install}" >&2; exit 2 ;;
esac
[[ $EUID == 0 ]]
for approval in IMPACT_UNPROTECTED_PROTOTYPE IMPACT_DEDICATED_NGINX IMPACT_LAN_REVIEWED; do
    [[ ${!approval:-} == yes ]] || { echo "Required approval: $approval=yes" >&2; exit 1; }
done
case "${IMPACT_PORTAL_LANDING:-status}" in
    demo|status) ;;
    *) echo "Invalid landing mode" >&2; exit 2 ;;
esac
exec 8>/run/lock/impact-appliance.lock
flock -n 8
echo "===== Preflight ====="
bash "$directory/enable-ap-autostart.sh" plan
nginx -t
echo "===== Persistent access point ====="
bash "$directory/enable-ap-autostart.sh" enable
echo "===== Persistent portal ====="
bash "$directory/enable-portal-autostart.sh" enable
echo "===== Website deployment ====="
bash "$directory/deploy-portal.sh" install
if [[ -n ${IMPACT_HOST:-} ]]; then
    bash "$directory/management.sh" install "$IMPACT_HOST" "${IMPACT_CERT:?}" "${IMPACT_KEY:?}"
fi
echo "===== Acceptance ====="
[[ $(nmcli -g connection.autoconnect connection show impact-vpn-ap) == yes ]]
[[ $(systemctl show nginx -p Restart --value) == on-failure ]]
systemctl is-enabled --quiet NetworkManager nginx
systemctl is-active --quiet NetworkManager nginx
[[ $(dig @192.168.50.1 impact.vpn +short +time=2 +tries=1) == 192.168.50.1 ]]
curl --noproxy '*' -fsS --max-time 5 http://192.168.50.1/ -o /dev/null
echo "Provisioning verified; cold-boot and client acceptance remain separate."
