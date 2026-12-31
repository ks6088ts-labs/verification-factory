#!/bin/sh
# One-command deployment with azd and Terraform. Procedure and settings: infra/DEPLOY.md.
#   deploy.sh local  [--preview] [--settings FILE]   deploy a new environment (or ENV_NAME) with local Terraform state
#   deploy.sh remote [--preview] [--settings FILE]   the same with remote Terraform state in Azure Blob Storage
#   deploy.sh down   [--settings FILE]               remove ENV_NAME (azd down), check leftovers, delete its state blob
# Inputs are environment variables or KEY=value lines in --settings FILE, which win for the names they contain
# (infra/DEPLOY.md, section 2). DEPLOY_DATE (YYMMDD), read once below, is the only date in generated names: the
# environment name cap6-YYMMDD and a dedicated state account. Export it once and every later run (preview, deploy,
# rerun after a failure, down) addresses the same environment. A new environment gets the default of every unset
# setting; an existing one changes only those given.
set -eu

die() { echo "deploy: $*" >&2; exit 1; }
say() { echo "deploy: $*"; }
usage="usage: $0 local|remote [--preview] [--settings FILE] | down [--settings FILE]"

mode=${1:-}
case "$mode" in local | remote | down) shift ;; *) die "$usage" ;; esac
preview=
while [ $# -gt 0 ]; do
  case "$1" in
    --preview) [ "$mode" != down ] || die "$usage"; preview=1 ;;
    --settings)
      [ $# -ge 2 ] && [ -f "$2" ] || die "--settings needs an existing file"
      case "$2" in /*) settings=$2 ;; *) settings="$(pwd)/$2" ;; esac
      set -a
      # shellcheck disable=SC1090
      . "$settings"
      set +a
      shift ;;
    *) die "$usage" ;;
  esac
  shift
done
cd "$(dirname "$0")/../.."

# azd prints "key not found" to stdout (exit 1), so discard the output of a failed lookup.
get() { _get_v=$(azd env get-value "$1" 2>/dev/null) || _get_v=; printf '%s\n' "$_get_v"; }

# ---------------------------------------------------------------- names, all derived from one date
env_given=${ENV_NAME:+1}${DEPLOY_DATE:+1}
DATE=${DEPLOY_DATE:-$(date +%y%m%d)}
printf '%s' "$DATE" | grep -Eq '^[0-9]{2}(0[1-9]|1[0-2])(0[1-9]|[12][0-9]|3[01])$' || die "DEPLOY_DATE must be YYMMDD: ${DATE}"
ENV_NAME=${ENV_NAME:-cap6-${DATE}}
# Container App names (ca-<env>-bank-a-portal) are limited to 32 characters, so the environment name to 15.
if ! printf '%s' "$ENV_NAME" | grep -Eq '^[a-z][a-z0-9-]{0,13}[a-z0-9]$' || printf '%s' "$ENV_NAME" | grep -q -- '--'; then
  die "ENV_NAME must be 2-15 lowercase letters, digits or single hyphens, starting with a letter: ${ENV_NAME}"
fi
location=${AZURE_LOCATION:-japaneast}
dedicated_rg="rg-tfstate-${ENV_NAME}"

# ---------------------------------------------------------------- prerequisites
# The hooks need GNU sha256sum and `base64 -w0`; on macOS use Homebrew coreutils when installed.
if [ "$(uname)" = Darwin ] && command -v brew >/dev/null 2>&1; then
  gnubin="$(brew --prefix coreutils 2>/dev/null || true)/libexec/gnubin"
  if [ -d "$gnubin" ]; then PATH="${gnubin}:${PATH}"; export PATH; fi
fi
for tool in az azd terraform uv openssl curl sha256sum; do
  command -v "$tool" >/dev/null 2>&1 || die "missing ${tool} (see infra/DEPLOY.md, section 1)"
done
printf x | base64 -w0 >/dev/null 2>&1 || die "base64 does not support -w0; on macOS run: brew install coreutils"
az account show >/dev/null 2>&1 || die "sign in first: az login"
azd auth login --check-status >/dev/null 2>&1 ||
  die "azd is not signed in: run 'azd config set auth.useAzCliAuth true' (reuse az login) or 'azd auth login'"
current_sub=$(az account show --query id -o tsv)
# Terraform's azuread provider reuses the Azure CLI's cached Microsoft Graph token. Graph can reject it (for example a
# Continuous Access Evaluation challenge after a role, PIM or policy change) although `az account show` still works.
if [ "$(az account show --query user.type -o tsv)" = user ]; then
  graph_token=$(az account get-access-token --resource-type ms-graph --query accessToken -o tsv) ||
    die "cannot get a Microsoft Graph token; sign in again: az logout && az login"
  graph_status=$(printf 'Authorization: Bearer %s\n' "$graph_token" |
    curl -s -o /dev/null --max-time 20 -w '%{http_code}' -H @- https://graph.microsoft.com/v1.0/me || true)
  unset graph_token
  case "$graph_status" in
    200) ;;
    401) die "Microsoft Graph rejected the cached Azure CLI token (for example Continuous Access Evaluation after a role or policy change); sign in again: az logout && az login" ;;
    *) die "cannot reach Microsoft Graph with the Azure CLI token (HTTP ${graph_status:-none}); check the network and sign-in" ;;
  esac
fi

# ---------------------------------------------------------------- environment
existing=
[ -f ".azure/${ENV_NAME}/.env" ] && existing=1
if [ "$mode" = down ]; then
  [ -n "$env_given" ] && [ -n "$existing" ] || die "set DEPLOY_DATE or ENV_NAME of an environment in .azure/ (azd env list)"
fi
if [ -n "$existing" ]; then
  azd env select "$ENV_NAME"
  env_sub=$(get AZURE_SUBSCRIPTION_ID)
  [ "$env_sub" = "$current_sub" ] || die "${ENV_NAME} uses subscription ${env_sub}; run: az account set --subscription ${env_sub}"
  say "using existing environment ${ENV_NAME}"
else
  sub=${AZURE_SUBSCRIPTION_ID:-$current_sub}
  azd env new "$ENV_NAME" --location "$location" --subscription "$sub" --no-prompt
  say "created environment ${ENV_NAME} (DEPLOY_DATE=${DATE})"
fi
[ "$(get AZURE_ENV_NAME)" = "$ENV_NAME" ] || die "azd did not select ${ENV_NAME}"
state_account=$(get TFSTATE_STORAGE_ACCOUNT)
local_state=".azure/${ENV_NAME}/infra/terraform.tfstate"
has_local_resources() { [ -s "$local_state" ] && ! grep -Eq '"resources": *\[ *\]' "$local_state"; }

# state_blob exists|delete [az options]: acts on this environment's state blob with Entra ID authentication.
state_blob() {
  _action=$1
  shift
  az storage blob "$_action" --subscription "$(get TFSTATE_SUBSCRIPTION_ID)" --account-name "$(get TFSTATE_STORAGE_ACCOUNT)" \
    --container-name "$(get TFSTATE_CONTAINER)" --name "$(get TFSTATE_KEY)" --auth-mode login "$@"
}

# ---------------------------------------------------------------- teardown
if [ "$mode" = down ]; then
  azd down --force --purge --no-prompt
  leftovers=0
  ./scripts/azd/leftovers.sh check || leftovers=$?
  if [ -n "$state_account" ]; then
    state_blob delete -o none && say "deleted state blob $(get TFSTATE_KEY)"
    rg=$(get TFSTATE_RESOURCE_GROUP)
    # Only the dedicated account this script names after the environment is deleted; a shared one is kept.
    if [ "$rg" = "$dedicated_rg" ]; then
      tsub=$(get TFSTATE_SUBSCRIPTION_ID)
      az lock delete --subscription "$tsub" --name tfstate-cannot-delete -g "$rg" --resource "$state_account" \
        --resource-type Microsoft.Storage/storageAccounts
      az group delete --subscription "$tsub" -n "$rg" --yes
      say "deleted dedicated state account ${state_account} and ${rg}"
    fi
  fi
  say "kept .azure/${ENV_NAME} (environment values and kit release key); remove it when no longer needed"
  [ "$leftovers" -eq 0 ] || die "leftovers remain; review and run: ENV_NAME=${ENV_NAME} ./scripts/azd/leftovers.sh purge"
  say "removed ${ENV_NAME}"
  exit 0
fi

# ---------------------------------------------------------------- Terraform state mode
if [ "$mode" = local ]; then
  [ -z "$state_account" ] || die "${ENV_NAME} uses remote state; run: ENV_NAME=${ENV_NAME} $0 remote"
else
  if [ -z "$state_account" ]; then
    has_local_resources && die "${ENV_NAME} was provisioned with local state; move it with tfstate.sh migrate (infra/DEPLOY.md, section 4.4)"
    azd env set TFSTATE_KEY "${TFSTATE_KEY:-ama-capstone.${ENV_NAME}.tfstate}"
    case "${TFSTATE_DEDICATED:-}" in
      "") ;;
      on)
        # Storage account names are global: the date plus a hash of subscription and environment keeps it unique.
        # Read the subscription first: a command substitution inside the pipeline runs concurrently with sha256sum.
        subscription=$(get AZURE_SUBSCRIPTION_ID)
        hash=$(printf '%s/%s' "$subscription" "$ENV_NAME" | sha256sum | cut -c1-8)
        [ ${#hash} -eq 8 ] || die "cannot derive the dedicated state account name (sha256sum failed)"
        azd env set TFSTATE_RESOURCE_GROUP "$dedicated_rg"
        azd env set TFSTATE_STORAGE_ACCOUNT "sttfstate${DATE}${hash}" ;;
      *) die "TFSTATE_DEDICATED must be empty or 'on'" ;;
    esac
  fi
  # Idempotent: creates or re-hardens the state account, checks Blob access and generates infra/backend.tf.
  ./scripts/azd/tfstate.sh bootstrap
  [ -n "$(get TFSTATE_STORAGE_ACCOUNT)" ] && [ -f infra/backend.tf ] || die "remote state is not ready"
fi

# ---------------------------------------------------------------- application settings
# setting NAME GIVEN VALUE DEFAULT: a given value always applies; a new environment gets DEFAULT; otherwise unchanged.
setting() {
  if [ -n "$2" ]; then azd env set "$1" "$3"
  elif [ -z "$existing" ]; then azd env set "$1" "$4"
  fi
}
setting REQUESTER_UPN "${REQUESTER_UPN+1}" "${REQUESTER_UPN-}" ""
setting DEMO_SINGLE_USER "${DEMO_SINGLE_USER+1}" "${DEMO_SINGLE_USER-}" on
setting APPROVER_UPN "${APPROVER_UPN+1}" "${APPROVER_UPN-}" ""
setting CAB_MEMBER_UPN "${CAB_MEMBER_UPN+1}" "${CAB_MEMBER_UPN-}" ""
setting LEGACY_EXPERT_UPN "${LEGACY_EXPERT_UPN+1}" "${LEGACY_EXPERT_UPN-}" ""
setting OPERATOR_IP "${OPERATOR_IP+1}" "${OPERATOR_IP-}" ""
setting FACTORY_RUNTIME_POLICY "${FACTORY_RUNTIME_POLICY+1}" "${FACTORY_RUNTIME_POLICY-}" ""
setting AI_GATEWAY "${AI_GATEWAY+1}" "${AI_GATEWAY-}" ""
setting DEFENDER_FOR_AI "${DEFENDER_FOR_AI+1}" "${DEFENDER_FOR_AI-}" ""
setting MODEL_GUARDRAILS "${MODEL_GUARDRAILS+1}" "${MODEL_GUARDRAILS-}" ""
setting MODEL_PROCESSING "${MODEL_PROCESSING+1}" "${MODEL_PROCESSING-}" ""
setting WORKER_IDENTITY "${WORKER_IDENTITY+1}" "${WORKER_IDENTITY-}" ""
setting AGENT_HOST "${AGENT_HOST+1}" "${AGENT_HOST-}" ""
setting HOSTED_AGENT_PRINCIPALS "${HOSTED_AGENT_PRINCIPALS+1}" "${HOSTED_AGENT_PRINCIPALS-}" ""
setting DRILL_HOST "${DRILL_HOST+1}" "${DRILL_HOST-}" ""
setting SANDBOX_DISK_IMAGE "${SANDBOX_DISK_IMAGE+1}" "${SANDBOX_DISK_IMAGE-}" ""
setting GITHUB_REPO "${GITHUB_REPO+1}" "${GITHUB_REPO-}" ""
azd env get-values | grep -E '^(REQUESTER_UPN|DEMO_SINGLE_USER|APPROVER_UPN|CAB_MEMBER_UPN|LEGACY_EXPERT_UPN|OPERATOR_IP|FACTORY_RUNTIME_POLICY|AI_GATEWAY|DEFENDER_FOR_AI|MODEL_GUARDRAILS|MODEL_PROCESSING|WORKER_IDENTITY|AGENT_HOST|HOSTED_AGENT_PRINCIPALS|DRILL_HOST|SANDBOX_DISK_IMAGE|TFSTATE_[A-Z_]*)=' || true

# ---------------------------------------------------------------- plan or deploy
if [ -n "$preview" ]; then
  # `azd provision --preview` runs no hooks, so resolve inputs and the backend with the preprovision hook first.
  sh ./scripts/azd/preprovision.sh
  azd provision --preview --no-prompt
  say "plan only. To deploy this environment: ENV_NAME=${ENV_NAME} $0 ${mode}"
  exit 0
fi
# The first `azd up` provisions before any image exists, so settings that need the real image (the federation monitor's
# /readyz liveness probe) only apply on the next provision; run it once, right after the images are deployed.
first_images=
[ -n "$(get SERVICE_APP_IMAGE_NAME)" ] || first_images=1
azd up --no-prompt
if [ -n "$first_images" ]; then
  say "first deployment: provisioning again to apply image-dependent settings (federation monitor liveness probe)"
  azd provision --no-prompt
fi

# ---------------------------------------------------------------- verify
if [ "$mode" = local ]; then
  has_local_resources || die "no local Terraform state in ${local_state}"
  say "local Terraform state: ${local_state}"
else
  [ "$(state_blob exists --query exists -o tsv)" = true ] || die "state blob $(get TFSTATE_KEY) not found"
  say "remote Terraform state: $(get TFSTATE_STORAGE_ACCOUNT)/$(get TFSTATE_CONTAINER)/$(get TFSTATE_KEY)"
fi
unhealthy=
for v in BANK_A_PORTAL_URL BANK_B_PORTAL_URL FED_PORTAL_URL; do
  url=$(get "$v")
  code=000
  attempt=0
  while [ -n "$url" ] && [ "$attempt" -lt 12 ]; do
    code=$(curl -s -o /dev/null --max-time 10 -w '%{http_code}' "${url}/healthz" || true)
    [ "$code" = 200 ] && break
    attempt=$((attempt + 1))
    sleep 10
  done
  say "${v} ${url:-unset} healthz ${code}"
  [ "$code" = 200 ] || unhealthy=1
done
[ -z "$unhealthy" ] || die "deployed, but a portal is not healthy; rerun the check later or see infra/DEPLOY.md, section 7"

say "done: ${ENV_NAME} (${mode} state). In another shell: export DEPLOY_DATE=${DATE} (or azd env select ${ENV_NAME})"
say "next: admin consent and verification (infra/DEPLOY.md, section 5); remove: ENV_NAME=${ENV_NAME} $0 down"
