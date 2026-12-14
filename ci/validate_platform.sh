#!/usr/bin/env bash
# Run in an isolated development environment with contracts validation tools installed.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
work=$(mktemp -d "${TMPDIR:-/tmp}/networkforge-platform.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
PYTHONPATH=.:src python -m contracts.validate
python -m build --wheel --outdir "$work/wheels" .
python -m build --wheel --outdir "$work/wheels" backend
python -m venv "$work/install"
"$work/install/bin/python" -m pip install --no-index --find-links "$work/wheels" networkforge-server
(cd "$work" && "$work/install/bin/python" -I -c 'import networkforge; from backend.internet_service import InternetService; from backend.session_service import SessionService')
echo "Independent wheel installation verified"
