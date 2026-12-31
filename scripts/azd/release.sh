#!/bin/sh
# Release checks for the selected azd environment. Conditions and drill: docs/operations.md.
#   release.sh snapshot FILE   record the image digest every app and job runs now (the rollback target)
#   release.sh verify          fail unless every app runs one healthy, current image and refuses anonymous API calls
#   release.sh rollback FILE   put the recorded digests back, then verify
# Rolling back changes images only. It never touches waves, approvals, evidence or databases.
set -eu

die() { echo "release: $*" >&2; exit 1; }
say() { echo "release: $*"; }
get() { azd env get-value "$1" 2>/dev/null || die "azd value $1 is not set"; }
usage="usage: $0 snapshot FILE | verify | rollback FILE"

mode=${1:-}
file=${2:-}
case "$mode" in
  verify) [ $# -eq 1 ] || die "$usage" ;;
  snapshot) [ $# -eq 2 ] || die "$usage" ;;
  rollback) [ $# -eq 2 ] && [ -s "$file" ] || die "rollback needs a non-empty snapshot file" ;;
  *) die "$usage" ;;
esac
rg=$(get AZURE_RESOURCE_GROUP)
acr=$(get AZURE_CONTAINER_REGISTRY_NAME)
apps="$(get APP_CONTAINER_APPS) $(get ORACLE_CONTAINER_APPS)"
jobs="$(get APP_JOBS) $(get ORACLE_IMAGE_JOBS)"

image_of() {
  if [ "$1" = app ]; then set -- containerapp "$2"; else set -- "containerapp job" "$2"; fi
  # shellcheck disable=SC2086
  az $1 show -g "$rg" -n "$2" --query "properties.template.containers[0].image" -o tsv
}

# A tag can be overwritten later, so the rollback target is always a digest.
pin() {
  case "$1" in
    *@sha256:*) printf '%s\n' "$1" ;;
    "$acr".*)
      digest=$(az acr repository show --name "$acr" --image "${1#*/}" --query digest -o tsv)
      [ -n "$digest" ] || die "no digest for $1"
      printf '%s@%s\n' "${1%:*}" "$digest" ;;
    *) die "$1 is not in $acr; there is no earlier release to return to" ;;
  esac
}

snapshot() {
  : >"$file.tmp"
  for kind in app job; do
    if [ "$kind" = app ]; then names=$apps; else names=$jobs; fi
    for name in $names; do
      image=$(image_of "$kind" "$name")
      pinned=$(pin "$image")
      printf '%s %s %s\n' "$kind" "$name" "$pinned" >>"$file.tmp"
    done
  done
  mv "$file.tmp" "$file"
  say "recorded $(wc -l <"$file" | tr -d ' ') images in $file"
}

rollback() {
  # Check the whole file before the first change: a half-applied rollback would mix two releases.
  while read -r kind name image extra; do
    case "$kind" in app | job) ;; *) die "invalid line in $file: $kind" ;; esac
    case " $apps $jobs " in *" $name "*) ;; *) die "$name does not belong to this environment" ;; esac
    case "$image" in "$acr".*@sha256:*) ;; *) die "$name has no digest-pinned image from $acr" ;; esac
    [ -z "$extra" ] || die "invalid line in $file: $name"
  done <"$file"
  while read -r kind name image extra; do
    say "$name -> ${image##*@}"
    if [ "$kind" = app ]; then
      az containerapp update -g "$rg" -n "$name" --image "$image" -o none </dev/null
    else
      az containerapp job update -g "$rg" -n "$name" --image "$image" -o none </dev/null
    fi
  done <"$file"
}

verify() {
  failed=
  for group in "$(get APP_CONTAINER_APPS)" "$(get ORACLE_CONTAINER_APPS)"; do
    expected=
    for name in $group; do
      image=$(pin "$(image_of app "$name")")
      expected=${expected:-$image}
      [ "$image" = "$expected" ] || { say "FAIL $name runs another image than its group"; failed=1; }
      health=
      attempt=0
      while [ "$attempt" -lt 18 ]; do
        latest=$(az containerapp show -g "$rg" -n "$name" --query "[properties.latestRevisionName, properties.latestReadyRevisionName]" -o tsv | tr '\n' ' ')
        # shellcheck disable=SC2086
        set -- $latest
        if [ $# -eq 2 ] && [ "$1" = "$2" ]; then
          health=$(az containerapp revision show -g "$rg" -n "$name" --revision "$1" --query properties.healthState -o tsv)
          [ "$health" = Healthy ] && break
        fi
        attempt=$((attempt + 1))
        sleep 10
      done
      if [ "$health" = Healthy ]; then say "ok   $name ${1} ${image##*@}"; else say "FAIL $name is not healthy on its latest revision"; failed=1; fi
    done
  done
  for key in BANK_A_PORTAL_URL BANK_B_PORTAL_URL FED_PORTAL_URL; do
    url=$(get "$key")
    path=/api/runs
    [ "$key" = FED_PORTAL_URL ] && path=/api/readiness
    health=$(curl -s -o /dev/null --max-time 20 -w '%{http_code}' "$url/healthz" || true)
    anonymous=$(curl -s -o /dev/null --max-time 20 -w '%{http_code}' "$url$path" || true)
    if [ "$health" = 200 ] && [ "$anonymous" = 401 ]; then
      say "ok   $key healthz 200, anonymous API 401"
    else
      say "FAIL $key healthz $health (expected 200), anonymous API $anonymous (expected 401)"
      failed=1
    fi
  done
  [ -z "$failed" ] || die "the release does not meet its conditions"
  say "release verified"
}

case "$mode" in
  snapshot) snapshot ;;
  rollback) rollback; verify ;;
  verify) verify ;;
esac
