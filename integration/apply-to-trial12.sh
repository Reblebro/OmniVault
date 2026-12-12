#!/usr/bin/env bash
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
target=${1:?Usage: apply-to-trial12.sh /path/to/fresh/Trial-12/source}
cd -- "$target"
sha256sum -c "$repo/integration/trial12-base.sha256"
for part in src tests tools; do
    for f in "$repo/$part/"*; do
        [[ ! -e "$part/${f##*/}" && ! -L "$part/${f##*/}" ]] || { echo 'An OmniVault file already exists; use a fresh source copy.' >&2; exit 1; }
    done
done
[[ ! -e src/omnivault_fixture.h && ! -L src/omnivault_fixture.h ]] || { echo "Existing fixture; use a fresh source copy." >&2; exit 1; }
tmp=$(mktemp)
trap 'rm -f -- "$tmp"' EXIT
python3 "$repo/tools/make_omnivault_fixture.py" > "$tmp"
git apply --check --unidiff-zero "$repo/integration/trial12-overlay.patch"
git apply --unidiff-zero "$repo/integration/trial12-overlay.patch"
for part in src tests tools; do cp -- "$repo/$part/"* "$part/"; done
cp -- "$tmp" src/omnivault_fixture.h
