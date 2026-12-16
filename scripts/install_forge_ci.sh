#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
version=0.11.1
if [[ "${1:-}" == --version && "$#" == 1 ]]; then
    printf '%s\n' "$version"
    exit 0
fi
if [[ "$#" != 0 ]]; then
    echo 'Usage: bash scripts/install_forge_ci.sh [--version]' >&2
    exit 2
fi
artifact_dir="$(mktemp -d)"
trap 'rm -rf "$artifact_dir"' EXIT
export FORGE_CI_DIST_REPOSITORY="${FORGE_CI_DIST_REPOSITORY:-markisrt4/forge-ci-dist}"
base="https://github.com/$FORGE_CI_DIST_REPOSITORY/releases/download/v$version"
for asset in bootstrap_quality.sh SHA256SUMS; do
    curl --fail --silent --show-error --location \
        "$base/$asset" --output "$artifact_dir/$asset"
done
(
    cd "$artifact_dir"
    grep -E '^[0-9a-f]{64}  bootstrap_quality[.]sh$' SHA256SUMS | sha256sum -c -
)
bash "$artifact_dir/bootstrap_quality.sh" "$version" "$PWD"

installed="$("$PWD/.venv-quality/bin/python" -I -c 'from importlib.metadata import version; print(version("forge-ci"))')"
if [[ "$installed" != "$version" ]]; then
    printf 'Forge CI version mismatch: expected %s, installed %s\n' "$version" "$installed" >&2
    exit 1
fi
