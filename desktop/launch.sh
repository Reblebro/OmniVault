#!/usr/bin/env bash
set -euo pipefail
umask 077
ulimit -c 0
if (( EUID == 0 )); then
  echo 'Run OmniVault as your regular desktop user, never sudo.' >&2
  exit 1
fi
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
target="$HOME/.local/share/omnivault-desktop-preview"
import_source=
case "${1:-}" in
  ""|--check) [[ $# -le 1 ]] || exit 2 ;;
  --import-csv)
    [[ $# == 2 && -f "$2" && ! -L "$2" && -O "$2" &&
      $(stat -c %a -- "$2") == 600 ]] ||
      { echo 'Select a regular, user-owned CSV with chmod 600.' >&2; exit 1; }
    import_source=$(realpath -e -- "$2")
    ;;
  *) echo 'Usage: bash launch.sh [--check | --import-csv /path/to/nordpass.csv]' >&2; exit 2 ;;
esac
if [[ -L "$target" ]]; then
  echo 'The OmniVault data directory cannot be a symlink.' >&2
  exit 1
fi
mkdir -p -m 700 -- "$target"
[[ -O "$target" && $(stat -c %a -- "$target") == 700 ]] ||
  { echo 'OmniVault requires an owner-only data directory.' >&2; exit 1; }
sum=$(sha256sum -- "$here/requirements.txt")
sum=${sum%% *}
[[ -x "$here/.venv/bin/python" && ! -L "$here/.venv" &&
   -f "$here/.venv/.omnivault-deps" &&
   "$(cat "$here/.venv/.omnivault-deps")" == "$sum" ]] ||
  { echo 'Install the verified preview dependencies first: bash setup.sh' >&2; exit 1; }
for name in omnivault.py storage.py nordpass.py; do
  [[ -f "$here/$name" && ! -L "$here/$name" ]] ||
    { echo "Missing OmniVault runtime file: $name" >&2; exit 1; }
done
args=(--unshare-all --unshare-user --disable-userns --cap-drop ALL --die-with-parent --new-session --clearenv
  --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64
  --ro-bind-try /etc/fonts /etc/fonts --proc /proc --dev /dev --tmpfs /tmp --dir /runtime
  --dir /app --ro-bind "$here/.venv" /app/.venv
  --ro-bind "$here/omnivault.py" /app/omnivault.py --ro-bind "$here/storage.py" /app/storage.py
  --ro-bind "$here/nordpass.py" /app/nordpass.py
  --bind "$target" /vault --chdir /app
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
assert not Path("/home").exists()
assert set(p.name for p in Path("/app").iterdir()) == {".venv", "omnivault.py", "storage.py", "nordpass.py"}
assert not Path("/import").exists()
status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
assert os.geteuid() != 0
assert all(int(status[name].strip(), 16) == 0 for name in ("CapEff", "CapPrm", "CapAmb"))
assert int(status["NoNewPrivs"]) == 1
print("Offline namespace, private vault mount, and no elevated privileges verified.")'
fi
[[ -n "${XDG_RUNTIME_DIR:-}" && "${WAYLAND_DISPLAY:-}" =~ ^wayland-[0-9]+$ ]] ||
  { echo 'Run this from the Pop!_OS Wayland desktop.' >&2; exit 1; }
wayland="$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
[[ -S "$wayland" ]] || { echo 'Wayland socket not available.' >&2; exit 1; }
if [[ -n "$import_source" ]]; then
  args+=(--dir /import --ro-bind "$import_source" /import/nordpass.csv)
fi
exec bwrap "${args[@]}" --ro-bind "$wayland" /runtime/wayland-0   /app/.venv/bin/python -B /app/omnivault.py
