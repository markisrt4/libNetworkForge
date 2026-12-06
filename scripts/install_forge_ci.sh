#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
version=0.10.1
artifact_dir="$(mktemp -d)"
trap 'rm -rf "$artifact_dir"' EXIT
base="https://github.com/markisrt4/forge-ci-dist/releases/download/v$version"
for asset in bootstrap_quality.sh SHA256SUMS; do
    curl --fail --silent --show-error --location \
        "$base/$asset" --output "$artifact_dir/$asset"
done
(
    cd "$artifact_dir"
    grep -E '^[0-9a-f]{64}  bootstrap_quality[.]sh$' SHA256SUMS | sha256sum -c -
)
bash "$artifact_dir/bootstrap_quality.sh" "$version" "$PWD"
