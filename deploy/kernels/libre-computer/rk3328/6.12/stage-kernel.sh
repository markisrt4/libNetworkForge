#!/usr/bin/env bash
# Stage a verified raw artifact or Debian image package without modifying the host.
set -Eeuo pipefail
trap 'echo "Staging failed at line $LINENO: $BASH_COMMAND" >&2' ERR
[[ $# == 2 ]] || { echo "Usage: stage-kernel.sh ARTIFACT_DIRECTORY_OR_IMAGE_DEB NEW_STAGE_DIRECTORY" >&2; exit 2; }
[[ $(uname -m) == aarch64 && $EUID != 0 ]] || { echo "Run as an ordinary ARM64 user" >&2; exit 1; }
recipe=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
artifact=$(realpath "$1")
[[ ! -e "$2" && ! -L "$2" ]] || { echo "Stage already exists" >&2; exit 1; }
stage=$(realpath -m "$2")
case "$stage/" in "$artifact/"*) echo "Nested stage forbidden" >&2; exit 2;; esac
work=$(mktemp -d)
created=0
complete=0
cleanup() {
    status=$?
    if [[ $created == 1 && $complete == 0 ]]; then rm -rf -- "$stage"; fi
    rm -rf -- "$work"
    exit "$status"
}
trap cleanup EXIT
if [[ -f "$artifact" ]]; then
    packages=$(dirname "$artifact")
    python3 - "$recipe" "$packages" "$(basename "$artifact")" <<'PY'
import importlib.util
import sys
from pathlib import Path

recipe, packages, name = sys.argv[1:]
spec = importlib.util.spec_from_file_location("validator", Path(recipe) / "validate-artifacts.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
directory = Path(packages)
if name not in module.verify_manifest(directory, directory / "SHA256SUMS"):
    raise SystemExit("Image package is not in the verified manifest")
PY
    [[ $(dpkg-deb -f "$artifact" Architecture) == arm64 ]]
    name=$(dpkg-deb -f "$artifact" Package)
    [[ "$name" == linux-image-* ]]
    release=${name#linux-image-}
    dpkg-deb -x "$artifact" "$work/package"
    source="$work/package"
    image="$source/boot/vmlinuz-$release"
    config="$source/boot/config-$release"
    systemmap="$source/boot/System.map-$release"
    dtb="$source/usr/lib/linux-image-$release/rockchip/rk3328-roc-cc.dtb"
    tree="$source/lib/modules/$release"
else
    bash "$recipe/verify-artifact.sh" "$artifact"
    release=$(cat "$artifact/kernel.release")
    image="$artifact/arch/arm64/boot/Image"
    config="$artifact/.config"
    systemmap="$artifact/System.map"
    dtb="$artifact/arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb"
    tree="$artifact/module-stage/lib/modules/$release"
fi
[[ "$release" =~ ^[a-zA-Z0-9._+-]+$ && "$release" != "$(uname -r)" ]]
[[ "$release" == *-forge-foundation-* || "$release" == *vepu2* ]]
for file in "$image" "$config" "$systemmap" "$dtb" "$tree/modules.dep"; do
    test -s "$file"
done
if [[ "$release" == *-forge-foundation-* ]]; then
    test -z "$(find "$tree" -name 'rk_vcodec.ko*' -print -quit)"
else
    test -n "$(find "$tree" -name 'rk_vcodec.ko*' -type f -print -quit)"
fi
mkdir -- "$stage"
created=1
mkdir -p "$stage/module-stage/lib/modules/$release"
cp -a "$tree/." "$stage/module-stage/lib/modules/$release/"
# Build/source links are not runtime modules and can refer outside the package.
for link in build source; do
    if [[ -L "$stage/module-stage/lib/modules/$release/$link" ]]; then
        rm -- "$stage/module-stage/lib/modules/$release/$link"
    fi
done
test -z "$(find "$stage/module-stage" -type l -print -quit)"
if gzip -t "$image" 2>/dev/null; then
    gzip -dc "$image" > "$stage/Image"
else
    install -m 0644 "$image" "$stage/Image"
fi
python3 - "$stage/Image" <<'PY'
import sys
with open(sys.argv[1], "rb") as stream:
    stream.seek(56)
    if stream.read(4) != b"ARM\x64":
        raise SystemExit("Invalid ARM64 Image magic")
PY
install -m 0644 "$dtb" "$stage/rk3328-roc-cc.dtb"
install -m 0644 "$config" "$stage/config"
install -m 0644 "$systemmap" "$stage/System.map"
printf '%s\n' "$release" > "$stage/kernel.release"
(
    cd "$stage"
    find module-stage -type f -print0 | sort -z | xargs -0 -r sha256sum > modules.SHA256SUMS
    sha256sum Image rk3328-roc-cc.dtb config System.map kernel.release modules.SHA256SUMS > stage.SHA256SUMS
)
complete=1
printf 'Staged %s at %s. No system files or boot settings changed.\n' "$release" "$stage"
