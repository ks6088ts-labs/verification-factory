#!/usr/bin/env bash
# Proves that accelerator/ (verigate) works on its own, as it would after `git subtree split --prefix accelerator`
# (ADR-I12). Copies only the files under accelerator/ into an empty directory, installs them there with the dependency
# versions pinned in uv.lock, and runs the toolkit's tests, both demos and its evidence freshness check. No file of the
# parent repository is visible to the copy. Usage: scripts/accelerator_standalone.sh (or make accelerator-standalone).
set -euo pipefail

root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$root"

# Tracked and new (not ignored) files only, so local caches and virtual environments are never copied.
git ls-files -z --cached --others --exclude-standard -- accelerator | while IFS= read -r -d '' path; do
  if [ -f "$path" ]; then
    mkdir -p "$work/$(dirname "$path")"
    cp "$path" "$work/$path"
  fi
done
uv export --frozen --package verigate --extra test --no-hashes --no-emit-workspace -q -o "$work/requirements.txt"

cd "$work/accelerator"
uv venv -q --python 3.13 .venv
uv pip install -q --python .venv/bin/python -r ../requirements.txt
uv pip install -q --python .venv/bin/python --no-deps -e .

.venv/bin/python -m pytest -q -p no:cacheprovider tests
for pack in packs/*/; do .venv/bin/verigate validate "$pack" >/dev/null; done
.venv/bin/verigate demo >/dev/null
.venv/bin/verigate demo --domain api >/dev/null
.venv/bin/verigate evaluate --check evidence
echo "accelerator-standalone: tests, demos and evidence check passed outside the parent repository"
