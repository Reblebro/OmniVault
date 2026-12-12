#!/usr/bin/env bash
set -euo pipefail
build=$(mktemp -d)
trap 'rm -rf -- "$build"' EXIT
common=(-O2 -std=c11 -Wall -Wextra -Werror -fsanitize=undefined -Isrc)
base=(src/omnivault.c src/omnivault_crypto.c src/update_manifest.c)
cc "${common[@]}" tests/test_omnivault.c "${base[@]}" -o "$build/vault"
cc "${common[@]}" tests/test_omnivault_store.c src/omnivault_store.c "${base[@]}" -o "$build/store"
cc -O2 -shared -fPIC -Isrc src/omnivault_crypto.c src/update_manifest.c -o "$build/reference.so"
"$build/vault"
"$build/store"
python3 tests/check_omnivault_crypto.py "$build/reference.so"
