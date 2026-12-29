#!/bin/sh
# Resolves deployment inputs before Terraform runs. Nothing secret is written to the azd environment.
set -eu
env_name=$(azd env get-value AZURE_ENV_NAME)
env_dir=".azure/${env_name}"
# azd prints "key not found" to stdout (exit 1), so discard the output of a failed lookup.
get() { _get_v=$(azd env get-value "$1" 2>/dev/null) || _get_v=; printf '%s\n' "$_get_v"; }

# Selects local or opt-in remote Terraform state for this environment (stops if local state is not migrated yet).
./scripts/azd/tfstate.sh sync

# Private endpoints only by default (organisational policy may force Key Vault / Storage to private access anyway).
[ -n "$(get OPERATOR_IP)" ] || azd env set OPERATOR_IP "" >/dev/null

[ -n "$(get REQUESTER_UPN)" ] || azd env set REQUESTER_UPN "$(az ad signed-in-user show --query userPrincipalName -o tsv)" >/dev/null
requester=$(get REQUESTER_UPN)
demo_single_user=$(get DEMO_SINGLE_USER)
case "$demo_single_user" in
  "" | on) ;;
  *) echo "DEMO_SINGLE_USER must be empty or 'on'" >&2; exit 1 ;;
esac
if [ "$demo_single_user" = "on" ]; then
  # Demo-only waiver: one person holds every human role set (see infra/DEPLOY.md, section 2.4).
  [ -n "$(get APPROVER_UPN)" ] || azd env set APPROVER_UPN "$requester" >/dev/null
  [ -n "$(get CAB_MEMBER_UPN)" ] || azd env set CAB_MEMBER_UPN "$requester" >/dev/null
  [ -n "$(get LEGACY_EXPERT_UPN)" ] || azd env set LEGACY_EXPERT_UPN "$requester" >/dev/null
  echo "WARNING: DEMO_SINGLE_USER=on. Segregation of duties between humans is waived (audited as SoDWaivedDemo); demo use only."
else
  if [ -z "$(get APPROVER_UPN)" ]; then
    echo "APPROVER_UPN is not set. Segregation of duties needs a second human (CAB / auditor):"
    echo "  azd env set APPROVER_UPN someone@yourtenant.onmicrosoft.com"
    echo "  (demo with one account only: azd env set DEMO_SINGLE_USER on)"
    azd env set APPROVER_UPN "" >/dev/null
  fi
  if [ -z "$(get CAB_MEMBER_UPN)" ]; then
    echo "CAB_MEMBER_UPN is not set. Wave approval needs two distinct CAB members (cab_quorum in kit/rules/readiness-policy.json):"
    echo "  azd env set CAB_MEMBER_UPN someone-else@yourtenant.onmicrosoft.com"
    azd env set CAB_MEMBER_UPN "" >/dev/null
  fi
  approver=$(get APPROVER_UPN)
  cab_member=$(get CAB_MEMBER_UPN)
  if [ "$requester" = "$approver" ] || { [ -n "$cab_member" ] && { [ "$cab_member" = "$requester" ] || [ "$cab_member" = "$approver" ]; }; }; then
    echo "REQUESTER_UPN, APPROVER_UPN and CAB_MEMBER_UPN must be different people" >&2
    echo "  (demo with one account only: azd env set DEMO_SINGLE_USER on)" >&2
    exit 1
  fi
  if [ -z "$(get LEGACY_EXPERT_UPN)" ]; then
    echo "LEGACY_EXPERT_UPN is not set. Every run stops after A1 (CatalogReviewRequired) until a legacy expert reviews the catalogue:"
    echo "  azd env set LEGACY_EXPERT_UPN expert@yourtenant.onmicrosoft.com"
    azd env set LEGACY_EXPERT_UPN "" >/dev/null
  elif [ "$(get LEGACY_EXPERT_UPN | tr '[:upper:]' '[:lower:]')" = "$(printf '%s' "$requester" | tr '[:upper:]' '[:lower:]')" ]; then
    echo "LEGACY_EXPERT_UPN must differ from REQUESTER_UPN: the requester resumes the run the expert reviews" >&2
    echo "  (demo with one account only: azd env set DEMO_SINGLE_USER on)" >&2
    exit 1
  fi
fi
if [ -z "$(get GITHUB_REPO)" ]; then
  url=$(git config --get remote.origin.url 2>/dev/null || true)
  repo=$(printf '%s' "$url" | sed -E 's#^(ssh://)?(git@|https://)github\.com[:/]##; s#\.git$##')
  azd env set GITHUB_REPO "$repo" >/dev/null
fi

# Kit release key (MVP): generated once per environment, kept outside git; only the public key is pinned in IaC.
key="${env_dir}/kit-publisher.pem"
if [ ! -f "$key" ]; then
  # A missing key with a pinned public key (e.g. a shared azd environment on another workstation) would rotate it.
  if [ -n "$(get KIT_PUBLISHER_PUBLIC_KEY_B64)" ]; then
    echo "${key} is missing but ${env_name} already pins a kit release public key." >&2
    echo "Copy the key from the original workstation, or rotate it deliberately:" >&2
    echo "  azd env set KIT_PUBLISHER_PUBLIC_KEY_B64 \"\"" >&2
    exit 1
  fi
  openssl ecparam -name prime256v1 -genkey -noout 2>/dev/null | openssl pkcs8 -topk8 -nocrypt -out "$key"
  chmod 600 "$key"
fi
pub=$(openssl ec -in "$key" -pubout 2>/dev/null)
azd env set KIT_PUBLISHER_PUBLIC_KEY_B64 "$(printf '%s\n' "$pub" | base64 -w0)" >/dev/null
azd env set KIT_PUBLISHER_KID "kit-release:${env_name}:$(printf '%s\n' "$pub" | sha256sum | cut -c1-16)" >/dev/null

for v in SERVICE_APP_IMAGE_NAME SERVICE_ORACLE_IMAGE_NAME; do
  [ -n "$(get "$v")" ] || azd env set "$v" "" >/dev/null
done
