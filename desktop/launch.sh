#!/usr/bin/env bash
set -euo pipefail
umask 077
ulimit -c 0
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
target="$HOME/.local/share/omnivault-desktop-preview"
case "${1:-}" in
  ""|--check) ;;
  *) echo 'Usage: bash launch.sh [--check]' >&2; exit 2 ;;
esac
if [[ -L "$target" ]]; then
  echo 'The OmniVault data directory cannot be a symlink.' >&2
  exit 1
fi
mkdir -p -m 700 -- "$target"
[[ -O "$target" && $(stat -c %a -- "$target") == 700 ]] ||
  { echo 'OmniVault requires an owner-only data directory.' >&2; exit 1; }
[[ -x "$here/.venv/bin/python" ]] ||
  { echo 'Install the preview dependencies first; see README.md.' >&2; exit 1; }
args=(--unshare-all --die-with-parent --new-session --clearenv
  --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64
  --proc /proc --dev /dev --tmpfs /tmp --dir /runtime
  --ro-bind "$here" /app --bind "$target" /vault --chdir /app
  --setenv PATH /usr/bin --setenv HOME /tmp --setenv LANG C.UTF-8
  --setenv PYTHONDONTWRITEBYTECODE 1 --setenv OMNIVAULT_DATA /vault
  --setenv GDK_BACKEND wayland --setenv GSETTINGS_BACKEND memory
  --setenv GTK_USE_PORTAL 0 --setenv NO_AT_BRIDGE 1
  --setenv XDG_RUNTIME_DIR /runtime --setenv WAYLAND_DISPLAY wayland-0)
if [[ "${1:-}" == --check ]]; then
  exec bwrap "${args[@]}" /app/.venv/bin/python -B -c '
from pathlib import Path
import os, socket
names = [line.split(":")[0].strip() for line in Path("/proc/net/dev").read_text().splitlines()[2:]]
assert names == ["lo"], names
assert len(Path("/proc/net/route").read_text().splitlines()) == 1
assert os.access("/vault", os.W_OK)
assert not Path("/run/user").exists()
print("Offline namespace and isolated vault mount verified.")'
fi
[[ -n "${XDG_RUNTIME_DIR:-}" && "${WAYLAND_DISPLAY:-}" =~ ^wayland-[0-9]+$ ]] ||
  { echo 'Run this from the Pop!_OS Wayland desktop.' >&2; exit 1; }
wayland="$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
[[ -S "$wayland" ]] || { echo 'Wayland socket not available.' >&2; exit 1; }
exec bwrap "${args[@]}" --ro-bind "$wayland" /runtime/wayland-0   /app/.venv/bin/python -B /app/omnivault.py
