#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [[ ${1:-} == --check-discovery ]]; then
    exec bash scripts/provision_discovery.sh --check
fi
if [[ ${1:-} == --with-discovery ]]; then
    bash scripts/provision_discovery.sh --install
fi
unset PYTHONPATH PYTHONHOME
export PYTHONNOUSERSITE=1
bash scripts/install_forge_ci.sh
python="$PWD/.venv-quality/bin/python"
if [[ -n "${TERMUX_VERSION:-}" || "${PREFIX:-}" == */com.termux/files/usr ]]; then
    "$python" -I -m forge_ci.provision -- -e .
else
    "$python" -I -m forge_ci.provision -- -e '.[dev]'
fi
