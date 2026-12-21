#!/usr/bin/env bash
# Manual installer for the tested Pop!_OS/Python 3.12 x86-64 preview.
set -euo pipefail
umask 077
[[ $EUID != 0 ]] || { echo 'Use your desktop user, not sudo.' >&2; exit 1; }
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
for cmd in bwrap sha256sum; do
  command -v "$cmd" >/dev/null || { echo "Missing tool: $cmd" >&2; exit 1; }
done
/usr/bin/python3 -I - <<'PY'
import sys, platform
if sys.version_info[:2] != (3,12) or platform.machine() != "x86_64":
    raise SystemExit("This lock file is for Linux x86-64 and Python 3.12.")
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk
PY
sum=$(sha256sum -- requirements.txt)
sum=${sum%% *}
if [[ -L .venv || -e .venv ]]; then
  if [[ -f .venv/.omnivault-deps && -x .venv/bin/python &&
          "$(cat .venv/.omnivault-deps)" == "$sum" ]]; then
    echo 'The setup marker already matches the dependency lock.'
    exit 0
  fi
  echo 'Existing dependency directory is not verified for this build. Move .venv aside and rerun.' >&2
  exit 1
fi
/usr/bin/python3 -m venv --system-site-packages .venv
PIP_CONFIG_FILE=/dev/null .venv/bin/python -m pip --isolated install --disable-pip-version-check \
  --require-hashes --only-binary=:all: --ignore-installed --no-cache-dir \
  --index-url https://pypi.org/simple -r requirements.txt
.venv/bin/python -I -c 'from pykeepass import PyKeePass; from cryptography.hazmat.primitives.kdf.argon2 import Argon2id'
printf '%s\n' "$sum" > .venv/.omnivault-deps
echo 'Verified dependencies installed. Run bash launch.sh --check before opening the preview.'
