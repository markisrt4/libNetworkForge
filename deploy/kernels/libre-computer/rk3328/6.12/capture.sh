#!/usr/bin/env bash
# Capture the experimental port without modifying the source index.
set -euo pipefail
if [[ $# != 3 ]]; then
    echo "Usage: capture.sh SOURCE BUILD NEW_BUNDLE_DIRECTORY" >&2
    exit 2
fi
source_dir=$(realpath "$1")
build_dir=$(realpath "$2")
bundle=$(realpath -m "$3")
base=6b2d05eda9163695b46215049050e745090ef1c9
test "$(git -C "$source_dir" rev-parse HEAD)" = "$base"
test -s "$build_dir/.config"
case "$bundle/" in "$source_dir/"*|"$build_dir/"*) exit 2;; esac
mkdir "$bundle"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export GIT_INDEX_FILE="$work/index"
git -C "$source_dir" read-tree "$base"
git -C "$source_dir" add -A -- arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dts arch/arm64/boot/dts/rockchip/rk3328.dtsi drivers/iommu/rockchip-iommu.c drivers/pmdomain/rockchip/pm-domains.c drivers/video/Kconfig drivers/video/Makefile drivers/video/rockchip include/soc/rockchip/pm_domains.h include/soc/rockchip/rockchip_iommu.h include/uapi/linux/rk-mpp.h
git -C "$source_dir" diff --cached --check
git -C "$source_dir" diff --cached --binary > "$bundle/vepu2.patch"
test -s "$bundle/vepu2.patch"
cp "$build_dir/.config" "$bundle/kernel.config"
printf '%s\n' "$base" > "$bundle/source.commit"
(
    cd "$bundle"
    sha256sum source.commit kernel.config vepu2.patch > SHA256SUMS
)
echo "Experimental bundle captured: $bundle"
echo "Review patch and configuration before sharing. Not hardware-certified."
