#!/usr/bin/env bash
# Configure boot ordering for an existing Impact-only nginx installation.
set -euo pipefail
target=/etc/systemd/system/nginx.service.d/impact-lan.conf
case "${1:-plan}" in
    plan) echo "Install $target: wait for private LAN and retry nginx startup."; exit 0 ;;
    enable) ;;
    *) echo "Usage: $0 {plan|enable}" >&2; exit 2 ;;
esac
[[ $EUID == 0 ]]
[[ ${IMPACT_DEDICATED_NGINX:-} == yes ]] || {
    echo "Confirm nginx is dedicated to Impact VPN." >&2; exit 1;
}
systemctl is-enabled --quiet NetworkManager
nginx -t
[[ -L /etc/nginx/sites-enabled/impact-vpn ]]
[[ $(find /etc/nginx/sites-enabled -mindepth 1 -maxdepth 1 | wc -l) == 1 ]]
[[ $(nmcli -g connection.autoconnect connection show impact-vpn-ap) == yes ]]
install -d -m 0755 "$(dirname "$target")"
[[ ! -L $target ]]
tmp="$(mktemp "${target}.XXXXXXXX")"
trap 'rm -f -- "$tmp"' EXIT
cat > "$tmp" <<'EOF'
[Unit]
Wants=NetworkManager.service
After=NetworkManager.service
StartLimitIntervalSec=0

[Service]
ExecStartPre=/bin/sh -c 'for i in $(seq 1 30); do ip -o -4 addr show | grep -F " 192.168.50.1/24 " >/dev/null && exit 0; sleep 1; done; exit 1'
Restart=on-failure
RestartSec=5s
TimeoutStartSec=90s
EOF
chmod 0644 "$tmp"
if [[ -e $target ]] && ! cmp -s "$tmp" "$target"; then
    echo "Existing override differs; review before replacing." >&2
    exit 1
fi
mv -fT "$tmp" "$target"
systemctl daemon-reload
systemctl enable nginx
systemctl start nginx
systemctl is-active --quiet nginx
curl --noproxy '*' -fsS --max-time 10 http://192.168.50.1/ -o /dev/null
echo "Portal boot readiness configured. Reboot acceptance required."
