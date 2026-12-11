#!/usr/bin/env bash
set -euo pipefail
output="$(realpath "$1")"
cd "$output"
sha256sum -c SHA256SUMS
release="$(modinfo -F vermagic 8852cu.ko | cut -d' ' -f1)"
[[ "$release" =~ ^6\.12\.73-forge-foundation-r[12]$ ]]
readelf -h 8852cu.ko | grep -E 'Machine:.*AArch64'
modinfo -F alias 8852cu.ko | grep -i 'v0BDApC832'
package="rtl8852cu-${release}"
version="1.19.22-103b4+forge1"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
install -D -m 0644 8852cu.ko "$work/lib/modules/$release/updates/forge/8852cu.ko"
install -D -m 0644 manifest.txt "$work/usr/share/doc/$package/manifest.txt"
mkdir -p "$work/DEBIAN"
cat > "$work/DEBIAN/control" <<EOF
Package: $package
Version: $version
Architecture: arm64
Maintainer: NetworkForge contributors
Depends: kmod
Description: Experimental RTL8852CU module for $release
EOF
for action in postinst postrm; do
    cat > "$work/DEBIAN/$action" <<EOF
#!/bin/sh
set -e
if [ -d /lib/modules/$release ]; then
    depmod -a $release
fi
EOF
    chmod 0755 "$work/DEBIAN/$action"
done
deb="${package}_${version}_arm64.deb"
dpkg-deb --root-owner-group --build "$work" "$deb"
test "$(dpkg-deb -f "$deb" Architecture)" = arm64
sha256sum 8852cu.ko manifest.txt build.log "$deb" > SHA256SUMS
