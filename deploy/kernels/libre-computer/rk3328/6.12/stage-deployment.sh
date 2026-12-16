#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 2 ]]; then
    echo "Usage: bash stage-deployment.sh BUILD_OUTPUT NEW_STAGE_DIRECTORY" >&2
    exit 2
fi
output=$(realpath "$1")
stage=$(realpath -m "$2")
script_dir=$(dirname "$(realpath "$0")")
python3 "$script_dir/validate-artifacts.py" "$output"
release=$(cat "$output/kernel.release")
[[ "$release" =~ ^[a-zA-Z0-9][a-zA-Z0-9._+-]*$ ]]
case "$stage/" in "$output/"*) exit 2;; esac
mkdir "$stage"
mkdir -p "$stage/boot/dtbs/$release/rockchip" "$stage/lib/modules"
cp "$output/arch/arm64/boot/Image" "$stage/boot/vmlinuz-$release"
cp "$output/arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb" "$stage/boot/dtbs/$release/rockchip/"
cp "$output/System.map" "$stage/boot/System.map-$release"
cp "$output/.config" "$stage/boot/config-$release"
cp -a "$output/module-stage/lib/modules/$release" "$stage/lib/modules/"
printf '%s\n' "$release" > "$stage/kernel.release"
(
    cd "$stage"
    find boot lib -type f -print0 | sort -z | xargs -0 -r sha256sum > SHA256SUMS
    sha256sum kernel.release >> SHA256SUMS
    sha256sum -c SHA256SUMS
)
echo "Deployment staged at $stage. No host boot files modified."
