#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
python -m venv .venv-quality
if [[ -n "${TERMUX_VERSION:-}" || "${PREFIX:-}" == */com.termux/files/usr ]]; then
    command -v ruff >/dev/null || { echo 'Install Ruff: pkg install ruff'; exit 1; }
    .venv-quality/bin/python -m pip install -e . pytest mypy
else
    .venv-quality/bin/python -m pip install -e '.[dev]'
fi
PATH="$PWD/.venv-quality/bin:$PATH" .venv-quality/bin/python ci/check_termux_quality_packages.py
