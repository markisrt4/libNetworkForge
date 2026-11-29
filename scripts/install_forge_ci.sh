#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
version=0.6.0
artifact_dir="$(mktemp -d)"
trap 'rm -rf "$artifact_dir"' EXIT
gh release download "v$version" --repo markisrt4/forge-ci \
    --pattern bootstrap_quality.sh --pattern SHA256SUMS --dir "$artifact_dir"
(
    cd "$artifact_dir"
    grep -E '^[0-9a-f]{64}  bootstrap_quality[.]sh$' SHA256SUMS | sha256sum -c -
)
bash "$artifact_dir/bootstrap_quality.sh" "$version" "$PWD"
