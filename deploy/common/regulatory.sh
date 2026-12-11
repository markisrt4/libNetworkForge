#!/usr/bin/env bash
# Select the distribution-provided upstream signed database.
configure_regulatory() {
    local country=$1
    [[ "$country" =~ ^[A-Z]{2}$ ]] || return 1
    update-alternatives --set regulatory.db /lib/firmware/regulatory.db-upstream
    [[ $(readlink -f /lib/firmware/regulatory.db.p7s) == */regulatory.db.p7s-upstream ]] || return 1
    iw reg reload
    iw reg set "$country"
    sleep 3
    iw reg get | grep -q "^country $country:"
}
