#!/usr/bin/env bash
# User-local desktop integration; never invokes sudo.
set -euo pipefail
mode=${1:---check}
if [[ $# -gt 1 ]]; then exit 2; fi
data=${XDG_DATA_HOME:-"$HOME/.local/share"}
entry="$data/applications/networkforge-explorer.desktop"
case "$mode" in
    --remove)
        rm -f -- "$entry"
        exit 0
        ;;
    --check|--install) ;;
    *) echo "Usage: $0 [--check|--install|--remove]" >&2; exit 2 ;;
esac
if [[ -n ${TERMUX_VERSION:-} || ${PREFIX:-} == */com.termux/files/usr ]]; then
    echo "Native desktop is not supported on Termux; use web mode."
    exit 1
fi
if [[ -z ${DISPLAY:-} && -z ${WAYLAND_DISPLAY:-} ]]; then
    echo "No graphical session detected."
    exit 1
fi
if ! command -v networkforge-explorer >/dev/null; then
    echo "Install the desktop extra: python -m pip install '.[desktop]'"
    exit 1
fi
if ! python -c 'import webview; import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk; gi.require_version("WebKit2", "4.1"); from gi.repository import WebKit2' 2>/dev/null; then
    echo "GTK/WebKit backend unavailable in the active Python environment."
    echo "Debian/Ubuntu: python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1"
    echo "Use a virtual environment with access to system site packages."
    exit 1
fi
if [[ $mode == --check ]]; then exit 0; fi
exe=$(command -v networkforge-explorer)
# Reject paths requiring desktop-entry escaping rather than generate unsafe Exec fields.
if [[ ! $exe =~ ^/[a-zA-Z0-9_./+-]+$ ]]; then
    echo "Unsupported executable path for desktop entry." >&2
    exit 1
fi
mkdir -p -- "$(dirname "$entry")"
printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=NetworkForge Explorer' \
    'Comment=Inspect local network connections and devices' "Exec=$exe" \
    'Terminal=false' 'Categories=Network;Utility;' > "$entry"
echo "Installed $entry"
