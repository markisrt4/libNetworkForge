#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo "Usage: verify-artifact.sh EXTRACTED_DIRECTORY" >&2; exit 2; }
recipe=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$1"
python3 "$recipe/validate-artifacts.py" .
release=$(cat kernel.release)
[[ "$release" =~ ^[a-zA-Z0-9._+-]+$ ]]
test -s "module-stage/lib/modules/$release/modules.dep"
test -s arch/arm64/boot/Image
test -s arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb
if [[ -f kernel.mode && $(cat kernel.mode) == foundation ]]; then
    [[ "$release" == *-forge-foundation-* ]]
    test -z "$(find module-stage -name 'rk_vcodec.ko*' -print -quit)"
else
    [[ "$release" == *vepu2* ]]
    test "$(modinfo -F vermagic drivers/video/rockchip/mpp/rk_vcodec.ko | cut -d' ' -f1)" = "$release"
fi
printf 'Verified experimental kernel %s; no installation performed.\n' "$release"
