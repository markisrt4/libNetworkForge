#!/usr/bin/env bash
# Extract the pinned MPP source into a new external build directory.
set -euo pipefail
[[ $# == 2 ]] || { echo "Usage: bash prepare.sh CLEAN_KERNEL_SOURCE NEW_OUTPUT" >&2; exit 2; }
source_dir=$(realpath "$1")
output=$(realpath -m "$2")
root=$(realpath "$(dirname "$0")/../../../kernels/libre-computer/rk3328/6.12")
bundle="$root/bundle"
base=$(cat "$bundle/source.commit")
test "$(git -C "$source_dir" rev-parse HEAD)" = "$base"
test -z "$(git -C "$source_dir" status --porcelain)"
(cd "$bundle"; sha256sum -c SHA256SUMS)
case "$output/" in "$source_dir/"*) exit 2;; esac
test ! -e "$output"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git -C "$source_dir" archive "$base" | tar -xf - -C "$work"
git -C "$work" apply "$bundle/vepu2.patch"
python3 "$root/apply-mpp-safety.py" "$work"
python3 "$root/apply-mpp-runtime.py" "$work"
mkdir "$output"
cp -a "$work/drivers/video/rockchip/mpp/." "$output/"
mkdir -p "$output/include/soc/rockchip" "$output/include/uapi/linux"
cp "$work/include/soc/rockchip/rockchip_iommu.h" "$output/include/soc/rockchip/"
cp "$work/include/uapi/linux/rk-mpp.h" "$output/include/uapi/linux/"
cat > "$output/Kbuild" <<'EOF'
obj-m := rk_vcodec.o
rk_vcodec-y := mpp_service.o mpp_common.o mpp_iommu.o mpp_vepu2.o
ccflags-y += -I$(src)/include -I$(src)/include/uapi
ccflags-y += -DCONFIG_ROCKCHIP_MPP_SERVICE_MODULE=1
ccflags-y += -DCONFIG_ROCKCHIP_MPP_VEPU2=1
CFLAGS_mpp_service.o += -DMPP_VERSION='"forge-external-vepu2"'
EOF
printf '%s\n' rockchip_iommu_mask_irq rockchip_iommu_enable rockchip_iommu_disable rockchip_pmu_idle_request > "$output/required-symbols.txt"
echo "Prepared experimental source; no module installed or loaded."
