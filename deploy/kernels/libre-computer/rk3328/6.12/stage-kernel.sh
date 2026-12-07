#!/usr/bin/env bash
# Stage a verified experimental kernel without modifying GRUB or installing packages.
set -euo pipefail
[[ $# == 2 ]] || { echo "Usage: stage-kernel.sh EXTRACTED_ARTIFACT NEW_STAGE_DIRECTORY" >&2; exit 2; }
[[ $(uname -m) == aarch64 ]] || { echo "ARM64 target required" >&2; exit 1; }
[[ $EUID != 0 ]] || { echo "Run as an ordinary user" >&2; exit 1; }
recipe=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
artifact=$(realpath "$1")
stage=$(realpath -m "$2")
bash "$recipe/verify-artifact.sh" "$artifact"
release=$(cat "$artifact/kernel.release")
[[ "$release" != "$(uname -r)" && "$release" == *vepu2* ]] || { echo "Refusing non-experimental or running release" >&2; exit 1; }
[[ ! -e "$stage" && ! -L "$stage" ]]
case "$stage/" in "$artifact/"*) exit 2;; esac
mkdir -- "$stage"
cp -a "$artifact/module-stage" "$stage/"
install -m 0644 "$artifact/arch/arm64/boot/Image" "$stage/Image"
install -m 0644 "$artifact/arch/arm64/boot/dts/rockchip/rk3328-roc-cc.dtb" "$stage/rk3328-roc-cc.dtb"
install -m 0644 "$artifact/.config" "$stage/config"
cp "$artifact/kernel.release" "$artifact/modules.SHA256SUMS" "$stage/"
(cd "$stage"; sha256sum -c modules.SHA256SUMS; sha256sum Image rk3328-roc-cc.dtb config kernel.release modules.SHA256SUMS > stage.SHA256SUMS)
printf 'Staged %s at %s. No system files or boot settings changed.\n' "$release" "$stage"
