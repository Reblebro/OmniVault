#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ $EUID != 0 ]] || { echo 'Register OmniVault as your normal user.' >&2; exit 1; }
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
share="${XDG_DATA_HOME:-$HOME/.local/share}"
id=org.omnivareth.OmniVault
apps="$share/applications"
icons="$share/icons/hicolor/scalable/apps"
# Desktop Exec is not shell syntax. Limit paths to plain local path characters
# (plus spaces), which the quoted executable argument handles.
for p in "$here" "$share"; do
  [[ "$p" =~ ^/[a-zA-Z0-9_.\ /-]+$ ]] ||
    { echo 'Move the app to a normal local directory first.' >&2; exit 1; }
done
[[ -x "$here/.venv/bin/python" && -f "$here/.venv/.omnivault-deps" ]] ||
  { echo 'Run bash setup.sh first.' >&2; exit 1; }
[[ -f "$here/omnivault.svg" && ! -L "$here/omnivault.svg" ]] || exit 1
mkdir -p -- "$apps" "$icons"
for f in "$apps/$id.desktop" "$icons/$id.svg"; do
  [[ ! -L "$f" ]] || { echo 'Existing launcher path is a symlink; nothing changed.' >&2; exit 1; }
done
pending=$(mktemp --tmpdir="$apps" .omnivault-desktop.XXXXXXXX)
pending_icon=$(mktemp --tmpdir="$icons" .omnivault-icon.XXXXXXXX)
trap 'rm -f -- "$pending" "$pending_icon"' EXIT
cat > "$pending" <<DESKTOP
[Desktop Entry]
Type=Application
Name=OmniVault
GenericName=Offline password vault
Comment=Local encrypted password vault (test preview)
Exec=/bin/bash "$here/launch.sh"
Icon=$icons/$id.svg
Terminal=false
StartupNotify=true
StartupWMClass=$id
Categories=Utility;Security;
Keywords=OmniVault;Passwords;Offline;Vault;
DESKTOP
if command -v desktop-file-validate >/dev/null; then
  desktop-file-validate "$pending"
fi
cat "$here/omnivault.svg" > "$pending_icon"
mv -T -- "$pending_icon" "$icons/$id.svg"
mv -T -- "$pending" "$apps/$id.desktop"
echo 'OmniVault is now registered in your app launcher.'
