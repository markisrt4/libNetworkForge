#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 4 ]]; then
    echo "Usage: build.sh IMAGE SOURCE BUNDLE OUTPUT" >&2
    exit 2
fi
image=$1
source_dir=$(realpath "$2")
bundle=$(realpath "$3")
output=$(realpath -m "$4")
[[ "$image" =~ @sha256:[0-9a-f]{64}$ || "$image" =~ ^sha256:[0-9a-f]{64}$ ]]
base=6b2d05eda9163695b46215049050e745090ef1c9
(
    cd "$bundle"
    sha256sum -c SHA256SUMS
    test "$(cat source.commit)" = "$base"
)
test "$(git -C "$source_dir" rev-parse HEAD)" = "$base"
test -z "$(git -C "$source_dir" status --porcelain)"
case "$output/" in "$source_dir/"*|"$bundle/"*) exit 2;; esac
mkdir "$output"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git -C "$source_dir" archive "$base" | tar -xf - -C "$work"
git -C "$work" apply --check "$bundle/vepu2.patch"
git -C "$work" apply "$bundle/vepu2.patch"
cp "$bundle/kernel.config" "$output/.config"
jobs=${JOBS:-$(nproc)}
[[ "$jobs" =~ ^[1-9][0-9]*$ ]]
runtime=${CONTAINER_RUNTIME:-docker}
case "$runtime" in docker|podman) ;; *) exit 2;; esac
args=(--rm --network none --user "$(id -u):$(id -g)" -v "$work:/source:ro" -v "$output:/output")
if [[ "$runtime" == podman ]]; then args+=(--userns=keep-id); fi
"$runtime" run "${args[@]}" "$image" bash -euc '
    args=(-C /source O=/output ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC=aarch64-linux-gnu-gcc-14 HOSTCC=gcc-14 LOCALVERSION=)
    make "${args[@]}" olddefconfig
    make "${args[@]}" -s kernelrelease > /output/kernel.release
    make "${args[@]}" -j"$1" Image modules dtbs
    test -s /output/drivers/video/rockchip/mpp/rk_vcodec.ko
    test -s /output/arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb
' bash "$jobs"
(
    cd "$output"
    sha256sum .config kernel.release arch/arm64/boot/Image arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb drivers/video/rockchip/mpp/rk_vcodec.ko Module.symvers System.map > SHA256SUMS
    printf '%s\n' "$image" > builder.image
    cp "$bundle/SHA256SUMS" input.SHA256SUMS
)
echo "Build complete; no installation or reboot performed."
