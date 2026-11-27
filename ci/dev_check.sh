#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source .venv-quality/bin/activate
if command -v termux-clipboard-set >/dev/null; then
    log=$(mktemp)
    trap 'rm -f "$log"' EXIT
    status=0
    python ci/quality_gate.py 2>&1 | tee "$log" || status=$?
    if (( status != 0 )); then termux-clipboard-set < "$log" || true; fi
    exit "$status"
fi
python ci/quality_gate.py
