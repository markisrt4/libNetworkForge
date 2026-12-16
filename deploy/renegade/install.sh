#!/usr/bin/env bash
# Prepare deployment without enabling or starting networking services.
set -euo pipefail

driver_recipe_path() {
    local source_root recipe
    source_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
    recipe="${NETWORKFORGE_PLATFORM_ROOT:-$source_root}/deploy/drivers/realtek/rtl8852cu/install.sh"
    if [[ ! -f "$recipe" ]]; then
        printf 'Missing RTL8852CU recipe at %s\n' "$recipe" >&2
        return 1
    fi
    printf '%s\n' "$recipe"
}

case "${1:-}" in
    --plan)
        recipe=$(driver_recipe_path)
        bash "$recipe" --plan
        echo "Router preparation is separate; no hotspot is activated."
        exit 0
        ;;
    --drivers-only)
        shift
        recipe=$(driver_recipe_path)
        exec bash "$recipe" "$@"
        ;;
    "")
        [[ $# == 0 ]] || exit 2
        ;;
    *)
        echo "Usage: install.sh [--plan | --drivers-only GCC_ARCHIVE GCC_SHA256 DRIVER_DEB DRIVER_SHA256 COUNTRY]" >&2
        exit 2
        ;;
esac

if [[ $(id -u) != 0 ]]; then
    echo "Run as root from a trusted checkout." >&2
    exit 1
fi
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
for command in python3 nmcli iw ip systemctl systemd-analyze; do
    command -v "$command" >/dev/null || {
        echo "Missing dependency: $command" >&2
        exit 1
    }
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'
umask 077
install -d -m 0700 /etc/networkforge /opt/networkforge
python3 -m venv /opt/networkforge/venv
/opt/networkforge/venv/bin/python -m pip install "$source_dir"
if [[ ! -e /etc/networkforge/router.toml && ! -L /etc/networkforge/router.toml ]]; then
    install -m 0600 "$source_dir/config/renegade.toml" /etc/networkforge/router.toml
fi
unit=/etc/systemd/system/networkforge-router.service
if [[ -e "$unit" || -L "$unit" ]]; then
    cmp -s "$source_dir/deploy/renegade/networkforge-router.service" "$unit" || {
        echo "Existing service differs; review manually." >&2
        exit 1
    }
else
    install -m 0644 "$source_dir/deploy/renegade/networkforge-router.service" "$unit"
fi
echo "Verifying router service..."
systemd-analyze verify "$unit"
systemctl daemon-reload
echo "Deployment prepared. No profile installed or service enabled."
echo "Configure router.toml and wifi-password before validation."
