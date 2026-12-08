#!/usr/bin/env bash
# Install or remove an isolated experimental kernel. Never reboot.
set -euo pipefail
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
[[ "$release" =~ ^[a-zA-Z0-9._+-]+$ && "$release" == *vepu2* && "$release" != "$(uname -r)" ]]
mountpoint -q /boot/efi
dest="/boot/efi/networkforge/$release"
modules="/lib/modules/$release"
entry="/etc/grub.d/42_networkforge_$release"
marker="$dest/networkforge-owned"
if [[ "$action" == remove ]]; then
    test -f "$marker"
    test "$(cat "$marker")" = "$release"
    rm -f -- "$entry"
    update-grub
    grub-script-check /boot/grub/grub.cfg
    rm -rf -- "$modules" "$dest"
    echo "Experimental kernel removed; running kernel untouched."
    exit 0
fi
(cd "$stage"; sha256sum -c stage.SHA256SUMS; sha256sum -c modules.SHA256SUMS)
for path in "$dest" "$modules" "$entry"; do
    [[ ! -e "$path" && ! -L "$path" ]] || { echo "Already exists: $path" >&2; exit 1; }
done
# Only support the known GRUB configuration: first entry remains default.
grep -Eq '^GRUB_DEFAULT=(0|"0")$' /etc/default/grub
test -z "$(find /etc/default/grub.d -type f -name '*.cfg' -print -quit 2>/dev/null || true)"
grub-script-check /boot/grub/grub.cfg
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
cp /boot/grub/grub.cfg "$work/original-grub.cfg"
cleanup() {
    status=$?
    if [[ "$committed" == 0 ]]; then
        if [[ "$created_entry" == 1 ]]; then
            rm -f -- "$entry"
            cp "$work/original-grub.cfg" /boot/grub/grub.cfg
        fi
        if [[ "$created_modules" == 1 ]]; then rm -rf -- "$modules"; fi
        if [[ "$created_dest" == 1 ]]; then rm -rf -- "$dest"; fi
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
depmod "$release"
mkinitramfs -o "$work/initrd.img" "$release"
install -m 0644 "$stage/Image" "$stage/rk3328-roc-cc.dtb" "$work/initrd.img" "$dest/"
cat > "$work/entry" <<EOF
#!/bin/sh
exec tail -n +3 \$0
menuentry 'NetworkForge experimental $release' --id 'networkforge-$release' {
    insmod part_gpt
    insmod part_msdos
    insmod fat
    search --no-floppy --fs-uuid --set=root $efi_uuid
    linux /networkforge/$release/Image root=UUID=$root_uuid ro rootwait
    initrd /networkforge/$release/initrd.img
    devicetree /networkforge/$release/rk3328-roc-cc.dtb
}
EOF
created_entry=1
install -m 0755 "$work/entry" "$entry"
grub-mkconfig -o "$work/grub.cfg"
grub-script-check "$work/grub.cfg"
# Ensure the first menu entry remains identical.
first_entry() { awk '/^menuentry / && !seen {print; seen=1}' "$1"; }
test -n "$(first_entry /boot/grub/grub.cfg)"
test "$(first_entry /boot/grub/grub.cfg)" = "$(first_entry "$work/grub.cfg")"
update-grub
grub-script-check /boot/grub/grub.cfg
committed=1
echo "Installed $release as a separate manual boot option. No reboot performed."
