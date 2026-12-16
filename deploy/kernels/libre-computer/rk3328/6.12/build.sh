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
python3 "$(dirname "$(realpath "$0")")/apply-dma-policy.py" "$work"
python3 "$(dirname "$(realpath "$0")")/apply-mpp-safety.py" "$work"
python3 "$(dirname "$(realpath "$0")")/apply-mpp-runtime.py" "$work"
cp "$bundle/kernel.config" "$output/.config"
"$work/scripts/config" --file "$output/.config" --disable IOMMU_DEFAULT_DMA_STRICT --disable IOMMU_DEFAULT_DMA_LAZY --enable IOMMU_DEFAULT_PASSTHROUGH --set-str LOCALVERSION "-vepu2-r3"
mode=${KERNEL_MODE:-combined}
revision=${FOUNDATION_REVISION:-r1}
case "$revision" in r1|r2) ;; *) exit 2;; esac
if [[ "$revision" == r2 ]]; then
    test "$mode" = foundation
    python3 "$(dirname "$(realpath "$0")")/apply-kernel-safety.py" "$work"
    python3 - "$work/arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dts" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
source = path.read_text()
for label in ("mpp_srv", "vepu", "vepu_mmu"):
    old = f'&{label} {{\n\tstatus = "okay";\n}};'
    if source.count(old) != 1:
        raise SystemExit(f"Unexpected device-tree anchor: {label}")
    source = source.replace(old, old.replace('"okay"', '"disabled"'), 1)
path.write_text(source)
PY
fi
case "$mode" in
    combined) ;;
    foundation)
        "$work/scripts/config" --file "$output/.config" --disable ROCKCHIP_MPP_SERVICE --disable ROCKCHIP_MPP_VEPU2 --set-str LOCALVERSION "-forge-foundation-$revision"
        ;;
    *) echo "Invalid KERNEL_MODE: $mode" >&2; exit 2;;
esac
printf '%s\n' "$mode" > "$output/kernel.mode"
cp "$output/.config" "$output/config.input"
jobs=${JOBS:-$(nproc)}
[[ "$jobs" =~ ^[1-9][0-9]*$ ]]
runtime=${CONTAINER_RUNTIME:-docker}
case "$runtime" in docker|podman) ;; *) exit 2;; esac
args=(--rm --network none --user "$(id -u):$(id -g)" -v "$work:/source" -v "$output:/output" -e BUILD_DEB="${BUILD_DEB:-0}" -e KERNEL_MODE="$mode" -e FOUNDATION_REVISION="$revision")
if [[ -n "${KERNEL_CCACHE_DIR:-}" ]]; then
    mkdir -p "$KERNEL_CCACHE_DIR"
    args+=(-v "$(realpath "$KERNEL_CCACHE_DIR"):/cache" -e USE_CCACHE=1 -e CCACHE_MAXSIZE=3G -e CCACHE_COMPILERCHECK=content)
fi
if [[ "$runtime" == podman ]]; then args+=(--userns=keep-id); fi
# Preserve image accounts and add a generic identity for the invoking UID/GID.
identity=$(mktemp -d)
trap 'rm -rf "$work" "$identity"' EXIT
"$runtime" run --rm --network none --entrypoint cat "$image" /etc/passwd > "$identity/passwd"
"$runtime" run --rm --network none --entrypoint cat "$image" /etc/group > "$identity/group"
uid=$(id -u)
gid=$(id -g)
if ! awk -F: -v uid="$uid" '$3 == uid {found=1} END {exit !found}' "$identity/passwd"; then
    printf 'forge-build-%s:x:%s:%s:Forge Kernel Builder:/output:/bin/bash\n' "$uid" "$uid" "$gid" >> "$identity/passwd"
fi
if ! awk -F: -v gid="$gid" '$3 == gid {found=1} END {exit !found}' "$identity/group"; then
    printf 'forge-build-%s:x:%s:\n' "$gid" "$gid" >> "$identity/group"
fi
chmod 644 "$identity/passwd" "$identity/group"
args+=(-v "$identity/passwd:/etc/passwd:ro" -v "$identity/group:/etc/group:ro")
"$runtime" run "${args[@]}" "$image" bash -euc '
    export DEBFULLNAME="Forge Kernel Builder" DEBEMAIL="kernel-builder@example.invalid"
    export HOME=/output
    export META_SUFFIX="${META_SUFFIX:-renegade-vepu2}" KDEB_CHANGELOG_DIST=bookworm
    id -un
    id -gn
    args=(-C /source O=/output ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC=aarch64-linux-gnu-gcc-14 HOSTCC=gcc-14 LOCALVERSION=)
    if [[ "${USE_CCACHE:-0}" == 1 ]]; then
        args+=(CC="ccache aarch64-linux-gnu-gcc-14")
        ccache --zero-stats
    fi
    make "${args[@]}" olddefconfig
    python3 /dev/stdin /output/.config /output/config.input <<'PY'
import sys
from pathlib import Path

def enabled(path):
    return {line.split("=")[0]: line.split("=")[1] for line in Path(path).read_text().splitlines() if line.startswith("CONFIG_") and line.endswith(("=y", "=m"))}
new, old = map(enabled, sys.argv[1:])
allowed = {"CONFIG_GCC_PLUGINS", "CONFIG_CC_CAN_LINK", "CONFIG_CC_CAN_LINK_STATIC"}
if new.get("CONFIG_IOMMU_DEFAULT_PASSTHROUGH") != "y":
    sys.exit("Required IOMMU passthrough configuration lost")
lost = sorted(key for key in old if new.get(key) != old[key] and key not in allowed)
for key in sorted((set(old) - set(new)) & allowed):
    print("Expected configuration difference:", key)
if lost:
    print("Unexpected disabled options:", *lost, sep="\n")
    sys.exit(1)
PY
    make "${args[@]}" -s kernelrelease > /output/kernel.release
    make "${args[@]}" -j"$1" Image modules dtbs
    make "${args[@]}" INSTALL_MOD_PATH=/output/module-stage modules_install
    release=$(cat /output/kernel.release)
    rm -f "/output/module-stage/lib/modules/$release/build" "/output/module-stage/lib/modules/$release/source"
    find /output/module-stage -type f -name "*.ko*" | sort > /output/module-inventory.txt
    if [[ "${USE_CCACHE:-0}" == 1 ]]; then ccache --show-stats; fi

    if [[ "$KERNEL_MODE" == combined ]]; then
        test -s /output/drivers/video/rockchip/mpp/rk_vcodec.ko
    else
        test ! -e /output/drivers/video/rockchip/mpp/rk_vcodec.ko
        for symbol in rockchip_iommu_mask_irq rockchip_iommu_enable rockchip_iommu_disable rockchip_pmu_idle_request; do
            awk -v symbol="$symbol" '\''$2 == symbol {found=1} END {exit !found}'\'' /output/Module.symvers
        done
    fi
    test -s /output/arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb
    if [[ "$FOUNDATION_REVISION" == r2 ]]; then
        dtb=/output/arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb
        for node in /mpp-srv /vepu@ff340000 /iommu@ff340800; do
            test "$(fdtget "$dtb" "$node" status)" = disabled
        done
    fi

' bash "$jobs"
(
    cd "$output"
    files=(.config kernel.release kernel.mode arch/arm64/boot/Image arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb Module.symvers System.map)
    if [[ "$mode" == combined ]]; then files+=(drivers/video/rockchip/mpp/rk_vcodec.ko); fi
    sha256sum "${files[@]}" > SHA256SUMS
    find module-stage -type f -print0 | sort -z | xargs -0 -r sha256sum > modules.SHA256SUMS
    test -s modules.SHA256SUMS
    sha256sum modules.SHA256SUMS >> SHA256SUMS
    printf '%s\n' "$image" > builder.image
    cp "$bundle/SHA256SUMS" input.SHA256SUMS
)
python3 "$(dirname "$(realpath "$0")")/validate-artifacts.py" "$output"
echo "Raw kernel artifacts validated."
if [[ "${BUILD_DEB:-0}" == 1 ]]; then
    "$runtime" run "${args[@]}" "$image" bash -euc '
    export DEBFULLNAME="Forge Kernel Builder" DEBEMAIL="kernel-builder@example.invalid"
    export HOME=/output KDEB_CHANGELOG_DIST=bookworm
    # Libre Computer mkdebian requires this variable even without meta packages.
    export META_SUFFIX="${META_SUFFIX:-}"
    if [[ "$BUILD_DEB" == 1 ]]; then
        # Validate packaging tools and identity before compilation.
        mkdir /output/deb-build
        cp /output/.config /output/deb-build/.config
        command -v dpkg-buildpackage
        command -v fakeroot
        dpkg-architecture -aarm64 -qDEB_HOST_ARCH
        make -C /source O=/output/deb-build ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC=aarch64-linux-gnu-gcc-14 HOSTCC=gcc-14 LOCALVERSION= olddefconfig
    fi
    if [[ "$BUILD_DEB" == 1 ]]; then
        mkdir /output/packages
        # dpkg-buildpackage writes binary packages above its working directory.
        cp /output/.config /output/deb-build/.config
        pkgargs=(-C /source O=/output/deb-build ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC=aarch64-linux-gnu-gcc-14 HOSTCC=gcc-14 LOCALVERSION=)
        if [[ "${USE_CCACHE:-0}" == 1 ]]; then pkgargs+=(CC="ccache aarch64-linux-gnu-gcc-14"); fi
        make "${pkgargs[@]}" -j"$1" KDEB_PKGVERSION=6.12.73-1 KDEB_SOURCENAME=linux-renegade-experimental bindeb-pkg
        find /output -maxdepth 1 -name "*.deb" -exec mv -t /output/packages {} +
        release=$(cat /output/kernel.release)
        for kind in image headers; do
            package=$(find /output/packages -name "linux-$kind-$release"'_*.deb' -print -quit)
            test -n "$package"
            test "$(dpkg-deb -f "$package" Architecture)" = arm64
        done
        (cd /output/packages; sha256sum *.deb > SHA256SUMS)
    fi
' bash "$jobs"
    python3 "$(dirname "$(realpath "$0")")/validate-artifacts.py" "$output" --require-debs
fi
echo "Build complete; no installation or reboot performed."
