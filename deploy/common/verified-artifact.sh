#!/usr/bin/env bash
# Verify an operator-supplied artifact against an independently trusted digest.
verify_artifact() {
    local file=$1 digest=$2
    [[ "$digest" =~ ^[a-fA-F0-9]{64}$ ]] || return 1
    [[ -f "$file" ]] || return 1
    printf '%s  %s\n' "$digest" "$file" | sha256sum --check --status
}
