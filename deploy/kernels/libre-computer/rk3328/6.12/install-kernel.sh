#!/usr/bin/env bash
# Install or remove an isolated experimental kernel. Never reboot.
set -Eeuo pipefail
trap 'echo "Kernel operation failed at line $LINENO: $BASH_COMMAND" >&2' ERR
recipe=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ $EUID == 0 && $(uname -m) == aarch64 && $# == 2 ]] || { echo "Usage (ARM64 root): $0 install STAGE | remove RELEASE" >&2; exit 2; }
exec 9>/run/lock/networkforge-kernel.lock
flock -n 9
action=$1
case "$action" in
install)
    stage=$(realpath "$2")
    release=$(cat "$stage/kernel.release")
    ;;
remove) release=$2;;
*) exit 2;;
esac
[[ "$release" =~ ^[a-zA-Z0-9._+-]+$ && ( "$release" == *vepu2* || "$release" == *-forge-foundation-* ) && "$release" != "$(uname -r)" ]]
mountpoint -q /boot/efi
dest="/boot/efi/networkforge/$release"
modules="/lib/modules/$release"
entry="/etc/grub.d/42_networkforge_$release"
marker="$dest/networkforge-owned"
config="/boot/config-$release"
systemmap="/boot/System.map-$release"
# Preserve a fixed GRUB default. Do not accept state-dependent saved or
# one-shot boot selection, and do not change the configured default.
effective_default=$(
    . /etc/default/grub
    for cfg in /etc/default/grub.d/*.cfg; do
        if [[ -f "$cfg" ]]; then . "$cfg"; fi
    done
    printf '%s' "${GRUB_DEFAULT:-0}"
)
[[ "$effective_default" == 0 || "$effective_default" == networkforge-* ]] || {
    echo "Unsupported GRUB default: $effective_default" >&2
    exit 1
}
environment=$(grub-editenv list)
[[ -z "$environment" ]] || {
    echo "Nonempty GRUB environment; refusing kernel operation" >&2
    exit 1
}
grub-script-check /boot/grub/grub.cfg
if [[ "$effective_default" == networkforge-* ]]; then
    grep -Fq -- "--id '$effective_default'" /boot/grub/grub.cfg || {
        echo "Configured GRUB default entry is missing: $effective_default" >&2
        exit 1
    }
fi
# Only accept a unique, complete top-level named entry.
named_entry() {
    awk -v id="$effective_default" '
        /^menuentry / && index($0, "--id \047" id "\047") {
            count++; active=1
        }
        active {print}
        active && /^}/ {active=0; closed++}
        END {if (count != 1 || closed != 1 || active) exit 1}
    ' "$1"
}
first_entry() {
    awk '/^menuentry / && !seen {active=1; seen=1}
         active {print}
         active && /^}/ {active=0; closed=1}
         END {if (!closed) exit 1}' "$1"
}
protected_entry() {
    if [[ "$effective_default" == 0 ]]; then
        first_entry "$1"
    else
        named_entry "$1"
    fi
}
original_default=$(protected_entry /boot/grub/grub.cfg)
test -n "$original_default"
preserves_default() {
    local candidate
    candidate=$(protected_entry "$1") || return 1
    [[ "$candidate" == "$original_default" ]]
}
if [[ "$action" == remove ]]; then
    [[ "$effective_default" != "networkforge-$release" ]] || { echo "Refusing removal of configured default" >&2; exit 1; }
    test -f "$marker"
    test "$(cat "$marker")" = "$release"
    # New installations record ownership of the additional boot metadata.
    if [[ -f "$dest/boot-metadata-owned" ]]; then
        (cd /boot; sha256sum -c "$dest/boot-metadata-owned")
    fi
    backup=$(mktemp -d)
    cp -a "$entry" "$backup/entry"
    cp -a /boot/grub/grub.cfg "$backup/grub.cfg"
    rm -- "$entry"
    if ! update-grub || ! grub-script-check /boot/grub/grub.cfg || ! preserves_default /boot/grub/grub.cfg; then
        cp -a "$backup/entry" "$entry"
        cp -a "$backup/grub.cfg" /boot/grub/grub.cfg
        rm -rf -- "$backup"
        exit 1
    fi
    if [[ -f "$dest/boot-metadata-owned" ]]; then
        rm -- "$config" "$systemmap"
    fi
    rm -rf -- "$modules" "$dest" "$backup"
    echo "Experimental kernel removed; running kernel untouched."
    exit 0
fi
python3 - "$recipe" "$stage" "$release" <<'PY'
import importlib.util
import sys
from pathlib import Path

recipe, directory, release = sys.argv[1:]
spec = importlib.util.spec_from_file_location("validator", Path(recipe) / "validate-artifacts.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
stage = Path(directory)
expected = {"Image", "rk3328-roc-cc.dtb", "config", "System.map", "kernel.release", "modules.SHA256SUMS"}
if module.verify_manifest(stage, stage / "stage.SHA256SUMS") != expected:
    raise SystemExit("Invalid stage manifest")
if release.endswith("-forge-foundation-r2"):
    module.verify_r2_isolation(stage / "rk3328-roc-cc.dtb")
files = module.verify_manifest(stage, stage / "modules.SHA256SUMS")
tree = stage / "module-stage"
actual = {p.relative_to(stage).as_posix() for p in tree.rglob("*") if p.is_file() or p.is_symlink()}
prefix = f"module-stage/lib/modules/{release}/"
if files != actual or not files or any(not p.startswith(prefix) for p in files):
    raise SystemExit("Invalid module inventory")
if "forge-foundation-" in release and any(Path(p).name.startswith("rk_vcodec.ko") for p in files):
    raise SystemExit("Foundation contains MPP")
PY
for path in "$dest" "$modules" "$entry" "$config" "$systemmap"; do
    [[ ! -e "$path" && ! -L "$path" ]] || { echo "Already exists: $path" >&2; exit 1; }
done
root_uuid=$(findmnt -n -o UUID /)
efi_uuid=$(findmnt -n -o UUID /boot/efi)
[[ "$root_uuid" =~ ^[a-fA-F0-9-]+$ && "$efi_uuid" =~ ^[a-fA-F0-9-]+$ ]]
# Reject special root layouts rather than guessing boot arguments.
[[ $(findmnt -n -o FSROOT /) == / ]]
work=$(mktemp -d)
committed=0
created_dest=0
created_modules=0
created_entry=0
created_config=0
created_systemmap=0
cp /boot/grub/grub.cfg "$work/original-grub.cfg"
cleanup() {
    status=$?
    trap - EXIT ERR
    set +e
    if [[ "$committed" == 0 ]]; then
        if [[ "$created_entry" == 1 ]]; then
            rm -f -- "$entry"
            cp "$work/original-grub.cfg" /boot/grub/grub.cfg
        fi
        if [[ "$created_modules" == 1 ]]; then rm -rf -- "$modules"; fi
        if [[ "$created_dest" == 1 ]]; then rm -rf -- "$dest"; fi
        if [[ "$created_config" == 1 ]]; then rm -f -- "$config"; fi
        if [[ "$created_systemmap" == 1 ]]; then rm -f -- "$systemmap"; fi
        sync
    fi
    rm -rf -- "$work"
    exit "$status"
}
trap cleanup EXIT
mkdir -p -- "$(dirname "$dest")"
mkdir -- "$dest"
created_dest=1
printf '%s\n' "$release" > "$marker"
mkdir -- "$modules"
created_modules=1
cp -a -- "$stage/module-stage/lib/modules/$release/." "$modules/"
created_config=1
install -m 0644 "$stage/config" "$config"
created_systemmap=1
install -m 0644 "$stage/System.map" "$systemmap"
(cd /boot; sha256sum "config-$release" "System.map-$release") > "$dest/boot-metadata-owned"
depmod "$release"
mkinitramfs -o "$work/initrd.img" "$release"
test -s "$work/initrd.img"
lsinitramfs "$work/initrd.img" > "$work/initramfs-inventory"
install -m 0644 "$stage/Image" "$stage/rk3328-roc-cc.dtb" "$work/initrd.img" "$dest/"
cat > "$work/entry" <<EOF
#!/bin/sh
exec tail -n +3 \$0
menuentry 'NetworkForge experimental $release' --id 'networkforge-$release' {
    insmod part_gpt
    insmod part_msdos
    insmod fat
    search --no-floppy --fs-uuid --set=root $efi_uuid
    linux /networkforge/$release/Image root=UUID=$root_uuid ro rootwait noquiet
    initrd /networkforge/$release/initrd.img
    devicetree /networkforge/$release/rk3328-roc-cc.dtb
}
EOF
created_entry=1
install -m 0755 "$work/entry" "$entry"
grub-mkconfig -o "$work/grub.cfg"
grub-script-check "$work/grub.cfg"
# Preserve both the first menu entry and the configured default.
test -n "$(first_entry /boot/grub/grub.cfg)"
test "$(first_entry /boot/grub/grub.cfg)" = "$(first_entry "$work/grub.cfg")"
preserves_default "$work/grub.cfg"
grep -F "networkforge-$release" "$work/grub.cfg"
if [[ "$effective_default" == networkforge-* ]]; then
    grep -Fq -- "--id '$effective_default'" "$work/grub.cfg"
fi
update-grub
grub-script-check /boot/grub/grub.cfg
diff -u <(first_entry "$work/original-grub.cfg") <(first_entry /boot/grub/grub.cfg)
preserves_default /boot/grub/grub.cfg
grep -F "networkforge-$release" /boot/grub/grub.cfg
if [[ "$effective_default" == networkforge-* ]]; then
    grep -Fq -- "--id '$effective_default'" /boot/grub/grub.cfg
fi
sync
committed=1
echo "Installed $release as a separate manual boot option. No reboot performed."
