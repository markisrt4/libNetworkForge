# Native Explorer desktop integration

Install the optional desktop extra in a graphical Linux environment:
```sh
python -m pip install '.[desktop]'
bash scripts/provision_explorer_desktop.sh --check
networkforge-explorer --allow 192.168.1.0/24
```

The GTK backend check targets Debian and Ubuntu with GTK 3 and WebKit2 4.1.
System dependencies must be installed by the operator; the script never invokes sudo.
A virtual environment may need access to system site packages for PyGObject.
Wayland and X11 sessions are detected; actual backend compatibility requires target testing.
Termux and headless sessions should use web mode.

Use `bash scripts/provision_explorer_desktop.sh --install` to add a user-local
application menu entry, or `--remove` to remove it. The menu entry starts with
no approved scan networks. Explicit CLI authorization remains required.

Desktop webview storage is placed under
`$XDG_CONFIG_HOME/networkforge/explorer/webview` (default: ~/.config).
Preferences are not trusted scan policy. Persistence depends on the selected
webview backend and must be verified on target. No HTTP server is requested.

## Qualification checklist

- Run full Forge CI validation, including strict typing and installed-package checks.
- Launch on Debian and Ubuntu graphical sessions; verify X11 and Wayland separately.
- Compare listening sockets before and during launch using `ss -lntup`.
- Confirm external links, downloads and unauthorized operations are rejected.
- Exercise scan cancellation and close the window while diagnostics are running.
- Restart and verify theme and preferences persist without granting scan authority.
- Verify browser mode remains compatible and desktop mode requires no web extra.

The current branding uses official palette values and a text wordmark fallback.
Official logo and licensed local font files are not yet bundled. Native backend
navigation enforcement and preference persistence require runtime qualification.
Do not mark Phase 3.1 complete until these outstanding requirements are resolved.
