#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
test -x .venv-quality/bin/python || {
    echo "Run bash scripts/setup_quality_env.sh first." >&2
    exit 1
}
unset PYTHONPATH PYTHONHOME
export PYTHONNOUSERSITE=1
artifact_dir="$(mktemp -d)"
trap 'rm -rf "$artifact_dir"' EXIT
gh release download v0.5.0 --repo markisrt4/forge-ci \
    --pattern 'forge_ci-0.5.0-*.whl' --pattern SHA256SUMS --dir "$artifact_dir"
(
    cd "$artifact_dir"
    sha256sum -c SHA256SUMS
)
.venv-quality/bin/python -m pip install --no-deps "$artifact_dir"/forge_ci-0.5.0-*.whl
.venv-quality/bin/python -c 'from importlib.metadata import version; assert version("forge-ci") == "0.5.0"'
