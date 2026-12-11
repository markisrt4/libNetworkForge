#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../common/external-module.sh"
output="$(realpath "$1")"
cd "$output"
sha256sum -c SHA256SUMS
release="$(modinfo -F vermagic 8852cu.ko | cut -d' ' -f1)"
foundation_release "$release"
validate_external_module 8852cu.ko "$release" 8852cu \
    'usb:v0BDApC832d*dc*dsc*dp*icFFiscFFipFFin*'
package="rtl8852cu-${release}"
version="1.19.22-103b4+forge1"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
stage="$work/package"
mkdir -m 0755 "$stage"
install -D -m 0644 8852cu.ko "$stage/lib/modules/$release/updates/forge/8852cu.ko"
install -D -m 0644 manifest.txt "$stage/usr/share/doc/$package/manifest.txt"
install -m 0644 manifest.json "$stage/usr/share/doc/$package/manifest.json"
mkdir -m 0755 "$stage/DEBIAN"
cat > "$stage/DEBIAN/control" <<EOF
Package: $package
Version: $version
Architecture: arm64
Maintainer: NetworkForge contributors
Depends: kmod
Description: Experimental RTL8852CU module for $release
EOF
{
    printf '#!/bin/bash\nset -euo pipefail\n'
    declare -f module_install_preflight
    printf 'module_install_preflight %q 8852cu\n' "$release"
} > "$stage/DEBIAN/preinst"
chmod 0755 "$stage/DEBIAN/preinst"
for action in postinst postrm; do
    cat > "$stage/DEBIAN/$action" <<EOF
#!/bin/sh
set -e
if [ -d /lib/modules/$release ]; then
    depmod -a $release
fi
EOF
    chmod 0755 "$stage/DEBIAN/$action"
done
deb="${package}_${version}_arm64.deb"
dpkg-deb --root-owner-group --build "$stage" "$deb"
test "$(dpkg-deb -f "$deb" Architecture)" = arm64
sha256sum 8852cu.ko manifest.txt manifest.json build.log "$deb" > SHA256SUMS
