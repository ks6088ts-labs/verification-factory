#!/usr/bin/env bash
# Writes a history-free public snapshot of HEAD without docs/internals/ into an empty directory outside this repository,
# then re-checks it there. Defaults to a new temporary directory, retained for review. The repository history contains
# private material, so publish only such a snapshot. Never pushes. Usage: scripts/public_snapshot.sh [empty directory]
# (or make public-snapshot [PUBLIC_OUT=<directory>]).
set -euo pipefail

out=${1:-}
root=$(git rev-parse --show-toplevel)
cd "$root"

if [ -n "$(git status --porcelain)" ]; then
  echo "the working tree has uncommitted changes; the snapshot is made from HEAD only, so commit first" >&2
  exit 1
fi
if [ -z "$out" ]; then
  out=$(mktemp -d "${TMPDIR:-/tmp}/verification-factory-public.XXXXXX")
fi
# Canonical path of a possibly missing directory: resolve the deepest existing ancestor and append the rest
# (`realpath -m` is GNU-only and absent on macOS).
canonical() {
  _dir=$1 _rest=
  while [ ! -d "$_dir" ]; do
    _rest="/$(basename "$_dir")$_rest"
    _dir=$(dirname "$_dir")
  done
  printf '%s%s\n' "$(cd -P "$_dir" && pwd -P)" "$_rest"
}
out=$(canonical "$out")
case "$out/" in
  "$root"/*) echo "the output directory must be outside the repository: $out" >&2; exit 1 ;;
esac
if [ -e "$out" ] && [ -n "$(ls -A "$out")" ]; then
  echo "the output directory must be empty: $out" >&2
  exit 1
fi

uv run --frozen python tools/check_public.py
mkdir -p "$out"
git archive --format=tar HEAD | tar -x -C "$out"
rm -rf "$out/docs/internals"
redacted=$(uv run --frozen python tools/public_redact.py "$out")

in_snapshot() { (cd "$out" && uv run --frozen --project "$root" "$@"); }
# The evidence indexes quote run and environment names, so render them again from the redacted records.
in_snapshot python tools/evidence_index.py
git -C "$out" init -q -b main
git -C "$out" add -A
git -C "$out" commit -q -F - <<EOF
Initial public release

Snapshot without private material. Identifiers redacted from evidence JSON (host names, managed-identity client IDs,
Container Apps domains, deployed resource names). Run manifests keep the hashes of the original records:
${redacted:-none}
EOF

in_snapshot python tools/check_public.py --snapshot
in_snapshot python tools/check_docs.py
in_snapshot python tools/evidence_index.py --check
in_snapshot python tools/build_site.py --check
in_snapshot pytest -q -p no:cacheprovider tests/test_check_public.py tests/test_docs.py tests/test_site.py tests/test_accelerator_boundary.py
echo "public snapshot: $out ($(git -C "$out" ls-files | wc -l) files, 1 commit). Review it, then push it manually."
