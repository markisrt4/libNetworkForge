#!/usr/bin/env bash
# Produce a separate repaired Debian header artifact on native ARM64 Bookworm.
set -euo pipefail
[[ $# == 2 ]] || { echo "Usage: bash repackage-headers.sh INPUT_DEB NEW_OUTPUT_DEB" >&2; exit 2; }
input=$(realpath "$1")
output=$(realpath -m "$2")
[[ ! -e "$output" ]]
[[ $(uname -m) == aarch64 ]]
[[ $(getconf GNU_LIBC_VERSION) == 'glibc 2.36' ]]
[[ $(dpkg-deb -f "$input" Architecture) == arm64 ]]
package=$(dpkg-deb -f "$input" Package)
[[ "$package" == linux-headers-*-forge-foundation-* ]]
script=$(realpath "$(dirname "$0")/repair-header-tools.sh")
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
dpkg-deb -R "$input" "$tmp/tree"
headers="$tmp/tree/usr/src/$package"
test -d "$headers"
bash "$script" "$headers"
rm -f "$headers/scripts/mod/modpost.original"
# Check every packaged ELF executable, not just the repaired utility.
while IFS= read -r -d '' executable; do
    if file -b "$executable" | grep -E 'ELF.*(executable|shared object)' >/dev/null; then
        if ! dependencies=$(ldd -v "$executable" 2>&1) ||
           grep -Eq "not found" <<< "$dependencies"; then
            printf "Unusable Bookworm header executable: %s\\n%s\\n" "$executable" "$dependencies" >&2
            exit 1
        fi
    fi
done < <(find "$headers" -type f -perm /111 -print0)
# Refresh package integrity metadata after replacing the executable.
(cd "$tmp/tree"; find . -path ./DEBIAN -prune -o -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums)
# Preserve kernel release and package identity; distinguish the repaired artifact.
dpkg-deb --root-owner-group -b "$tmp/tree" "$tmp/repaired.deb"
cp --no-clobber "$tmp/repaired.deb" "$output"
(cd "$(dirname "$output")"; sha256sum "$(basename "$output")" > "$(basename "$output").sha256")
