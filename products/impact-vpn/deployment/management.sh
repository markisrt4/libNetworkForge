#!/usr/bin/env bash
# Install a separate HTTPS virtual host on the existing prototype LAN.
set -Eeuo pipefail
umask 022
trap 'echo "Management preflight or transaction failed at line $LINENO" >&2' ERR
product=$(cd "$(dirname "$0")/.." && pwd)
radio=/etc/systemd/system/impact-radio.service
web=/etc/systemd/system/impact-web.service
site=/etc/nginx/conf.d/impact-management.conf
app=/opt/impact-management
targets=("$radio" "$web" "$site" "$app")
units=(impact-radio.service impact-web.service)
case ${1:-plan} in
    plan) echo "Install restricted radio and web services plus $site. Leave HTTP and AP untouched. Requires /etc/impact/{admin,radio.json} and trusted TLS."; exit ;;
    install|remove) ;;
    *) echo "Usage: $0 plan|install HOST FULLCHAIN KEY|remove" >&2; exit 2 ;;
esac
[[ $EUID == 0 && ${IMPACT_LAN_REVIEWED:-} == yes ]] || { echo "Requires root and reviewed LAN isolation" >&2; exit 1; }
exec 7>/run/impact-management.lock
flock -n 7
for cmd in systemctl nginx curl cmp; do command -v "$cmd" >/dev/null; done
nginx -t
systemctl is-active --quiet nginx
for path in "${targets[@]}"; do
    [[ ! -L $path && $(realpath -m "$path") == "$path" ]]
done
existing=no
if [[ -e $app ]]; then
    [[ -f $app/.impact-owned && ! -L $app/.impact-owned && $(stat -c %u "$app") == 0 ]]
    (cd / && sha256sum -c --quiet "$app/.impact-owned")
    existing=yes
else
    for path in "${targets[@]}"; do [[ ! -e $path ]]; done
    if [[ $1 == remove ]]; then exit 0; fi
fi
if [[ $1 == install ]]; then
    for cmd in gunicorn nmcli ip iw ethtool openssl useradd; do command -v "$cmd" >/dev/null; done
    [[ $# == 4 && $2 =~ ^([a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}$ ]]
    for path in "$3" "$4"; do [[ $path =~ ^/[A-Za-z0-9_./-]+$ && -f $path ]]; done
    [[ $(stat -Lc '%u:%a' "$4") =~ ^0:(400|600)$ ]]
    openssl x509 -in "$3" -checkend 86400 -noout
    openssl verify -verify_hostname "$2" -untrusted "$3" "$3"
    [[ $(stat -c '%u:%a' /etc/impact) == 0:700 && ! -L /etc/impact && ! -L /etc/impact/radio.json ]]
    cd "$product"
    sources=(../../src/networkforge web ../../backend configuration ../../clients/javascript)
    for source in "${sources[@]}"; do
        [[ -d $source && ! -L $source ]]
        links=$(find "$source" -type l -print -quit)
        [[ -z $links ]]
    done
    cmp ../../clients/javascript/networkforge-client.js web/networkforge-client.js
    cmp -n "$(stat -c %s ../../clients/javascript/internet-api.js)" ../../clients/javascript/internet-api.js web/internet-api.js
    PYTHONPATH=../..:../../src /usr/bin/python3 -B - <<'PY'
import json, re, dbus, gunicorn
from pathlib import Path
from backend.credentials import Credential
from networkforge.upstream_wifi import UpstreamAdapter
from networkforge.upstream_control import Wireless
Credential.load(Path("/etc/impact/admin"))
config=json.loads(Path("/etc/impact/radio.json").read_text())
adapter=UpstreamAdapter(**config["adapter"])
if not re.fullmatch("[a-zA-Z0-9_.-]{1,15}",config["wired"]) or config["wired"] in (adapter.interface,adapter.lan_interface):
    raise ValueError("Invalid wired interface")
if config.get("probe") and not re.fullmatch(r"https://[a-z0-9.-]+/[a-zA-Z0-9./_-]*",config["probe"]):
    raise ValueError("Invalid HTTPS check address")
Wireless(adapter,Path("/var/lib/impact-radio"),config["lan_uuid"]).current()
PY
    if ! id impact-web >/dev/null 2>&1; then
        useradd --system --user-group --no-create-home --shell /usr/sbin/nologin impact-web
    fi
    [[ $(getent passwd impact-web | cut -d: -f7) == /usr/sbin/nologin ]]
    [[ $(id -Gn impact-web) == impact-web && $(id -u impact-web) != 0 ]]
fi
backup=$(mktemp -d /var/backups/impact-management.XXXXXXXX)
echo "Recovery directory $backup"
for path in "${targets[@]}"; do
    if [[ -e $path ]]; then cp -a "$path" "$backup/"; fi
done
restore() {
    status=$?
    trap - EXIT
    if ((status)); then
        echo "Management change failed. Restoring from $backup" >&2
        set +e
        systemctl disable --now "${units[@]}"
        for path in "${targets[@]}"; do
            if [[ -e $path ]]; then mv "$path" "$backup/failed-${path##*/}"; fi
            if [[ -e $backup/${path##*/} ]]; then cp -a "$backup/${path##*/}" "$path"; fi
        done
        systemctl daemon-reload
        if [[ $existing == yes ]]; then systemctl enable --now "${units[@]}"; fi
        nginx -t && systemctl reload nginx || echo "Check nginx recovery" >&2
    fi
    exit "$status"
}
trap restore EXIT
if [[ $existing == yes ]]; then
    systemctl disable --now "${units[@]}"
    for path in "${targets[@]}"; do mv "$path" "$backup/old-${path##*/}"; done
fi
if [[ $1 == install ]]; then
    install -d -m 0755 "$app" "$app/backend" "$app/web"
    install -m 0644 ../../backend/*.py "$app/backend/"
    install -m 0644 web/* "$app/web/"
    cp -R ../../src/networkforge "$app/"
    find "$app" -name '*.pyc' -delete
    for source in web/*; do cmp "$source" "$app/$source"; done
    install -m 0644 configuration/impact-radio.service "$radio"
    sed "s|@HOST@|$2|g" configuration/impact-web.service > "$web"
    sed -e "s|@HOST@|$2|g" -e "s|@CERT@|$3|g" -e "s|@KEY@|$4|g" configuration/management.conf > "$site"
    { sha256sum "$radio" "$web" "$site" "$app"/web/* "$app"/backend/*.py
      find "$app/networkforge" -type f -name '*.py' -exec sha256sum {} +
    } > "$app/.impact-owned"
fi
systemctl daemon-reload
nginx -t
if [[ $1 == install ]]; then
    systemctl enable --now "${units[@]}"
fi
systemctl reload nginx
if [[ $1 == install ]]; then
    for attempt in {1..15}; do
        sleep 1
        if curl -q --noproxy '*' --max-time 3 --resolve "$2:443:192.168.50.1" -fsS "https://$2/internet.html" -o "$backup/page" &&
           cmp -s "$backup/page" "$app/web/internet.html" &&
           [[ $(curl -q --noproxy '*' --max-time 3 --resolve "$2:443:192.168.50.1" -so /dev/null -w '%{http_code}' "https://$2/api/v1/status") == 401 ]] &&
           [[ -S /run/impact-radio/control ]] && systemctl is-active --quiet impact-web && systemctl is-active --quiet impact-radio; then
            echo "HTTPS ready. Verify from a LAN client."
            exit 0
        fi
    done
    exit 1
fi
echo "HTTPS services removed. Enrollment and NetworkManager profiles retained."
