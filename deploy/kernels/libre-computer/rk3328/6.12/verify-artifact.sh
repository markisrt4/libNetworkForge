#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo "Usage: verify-artifact.sh EXTRACTED_DIRECTORY" >&2; exit 2; }
cd "$1"
sha256sum -c SHA256SUMS
sha256sum -c modules.SHA256SUMS
release=$(cat kernel.release)
[[ "$release" =~ ^[a-zA-Z0-9._+-]+$ ]]
test -s "module-stage/lib/modules/$release/modules.dep"
test -s arch/arm64/boot/Image
test -s arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb
test "$(modinfo -F vermagic drivers/video/rockchip/mpp/rk_vcodec.ko | cut -d' ' -f1)" = "$release"
printf 'Verified experimental kernel %s; no installation performed.\n' "$release"
