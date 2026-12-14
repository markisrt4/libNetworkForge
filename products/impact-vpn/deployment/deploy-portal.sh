#!/usr/bin/env bash
# Deploy the informational portal on an already provisioned LAN.
set -euo pipefail
product="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
site=/etc/nginx/sites-available/impact-vpn
enabled=/etc/nginx/sites-enabled/impact-vpn
root=/var/www/impact
assets=(index.html style.css setup.html demo.html demo.css demo.js home.html work.html vpn-info.html impact.html impact.js internet.html internet.js internet-api.js networkforge-client.js session.js status.js)
landing="${IMPACT_PORTAL_LANDING:-status}"
case "$landing" in
    status|demo) ;;
    *) echo "Invalid IMPACT_PORTAL_LANDING: use status or demo" >&2; exit 2 ;;
esac
case "${1:-plan}" in
    plan)
        printf 'Deploy portal assets to %s and configuration to %s\n' "$root" "$site"
        printf 'Landing page: %s\n' "$landing"
        printf 'Requires existing 192.168.50.1/24 LAN, reviewed firewall and active Nginx.\n'
        exit 0 ;;
    install) ;;
    *) echo "Usage: $0 {plan|install}" >&2; exit 2 ;;
esac
[[ $EUID == 0 ]] || { echo "Run install as root" >&2; exit 1; }
[[ ${IMPACT_LAN_REVIEWED:-} == yes ]] || {
    echo "Review LAN/WAN isolation first; set IMPACT_LAN_REVIEWED=yes" >&2
    exit 1
}
exec 9>/run/lock/impact-portal.lock
flock -n 9
ip -o -4 addr show | grep -F ' 192.168.50.1/24 ' >/dev/null
systemctl is-active --quiet nginx
nginx -t
[[ -d $root && ! -L $root && -f $site && ! -L $site ]]
if grep -Eiq "(ssl|443|include[[:space:]])" "$site"; then echo "Refusing to replace custom or TLS configuration" >&2; exit 1; fi
[[ -L $enabled && $(readlink -f "$enabled") == "$site" ]]
for asset in "${assets[@]}"; do
    [[ -f $product/web/$asset && ! -L $root/$asset ]]
done
backup="$(mktemp -d /var/backups/impact-portal.XXXXXXXX)"
chmod 0700 "$backup"
cp -p -- "$site" "$backup/site"
for asset in "${assets[@]}"; do
    if [[ -e $root/$asset ]]; then
        [[ -f $root/$asset ]]
        cp -p -- "$root/$asset" "$backup/$asset"
    fi
done
publish() {
    local source=$1 destination=$2 temporary
    temporary="$(mktemp "${destination}.XXXXXXXX")"
    if ! install -o root -g root -m 0644 "$source" "$temporary" ||
        ! mv -fT -- "$temporary" "$destination"; then
        rm -f -- "$temporary"
        return 1
    fi
}
rollback() {
    local status=$?
    trap - EXIT
    if (( status != 0 )); then
        set +e
        local failed=0 asset
        publish "$backup/site" "$site" || failed=1
        for asset in "${assets[@]}"; do
            if [[ -f $backup/$asset ]]; then
                publish "$backup/$asset" "$root/$asset" || failed=1
            else
                rm -f -- "$root/$asset" || failed=1
            fi
        done
        nginx -t && systemctl reload nginx || failed=1
        if (( failed )); then
            echo "Rollback incomplete; inspect $backup" >&2
        else
            echo "Previous portal restored from $backup" >&2
        fi
    fi
    exit "$status"
}
trap rollback EXIT
for asset in "${assets[@]}"; do
    publish "$product/web/$asset" "$root/$asset"
done
if [[ $landing == demo ]]; then
    sed 's/index index.html;/index demo.html;/' "$product/configuration/nginx.conf.example" > "$backup/demo-site"
    publish "$backup/demo-site" "$site"
else
    publish "$product/configuration/nginx.conf.example" "$site"
fi
nginx -t
systemctl reload nginx
# Reload is asynchronous: old workers may still answer briefly.
verify_page() {
    local route=$1 expected=$2
    curl --noproxy '*' -fsS --max-time 2 -D "$backup/response-headers" \
        "http://192.168.50.1/$route" -o "$backup/response-body" || return 1
    grep -i '^Content-Security-Policy:' "$backup/response-headers" |
        grep -Fi "script-src 'self'" >/dev/null || return 1
    cmp -s "$backup/response-body" "$expected"
}
ready=no
for attempt in {1..15}; do
    if verify_page demo.html "$product/web/demo.html" &&
        verify_page home.html "$product/web/home.html" &&
        verify_page work.html "$product/web/work.html" &&
        verify_page impact.html "$product/web/impact.html" &&
        { [[ $landing != demo ]] || verify_page "" "$product/web/demo.html"; }; then
        ready=yes
        break
    fi
    echo "Waiting for updated nginx workers (attempt $attempt/15)"
    sleep 1
done
if [[ $ready != yes ]]; then
    echo "Portal acceptance failed after reload; rolling back." >&2
    cat "$backup/response-headers" >&2
    exit 1
fi
for asset in "${assets[@]}"; do
    curl --noproxy '*' -fsS --max-time 10 "http://192.168.50.1/$asset" -o "$backup/response-body"
    cmp "$backup/response-body" "$product/web/$asset"
    cmp "$root/$asset" "$product/web/$asset"
done
printf 'Portal deployed. Previous files retained at %s\n' "$backup"
