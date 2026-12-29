#!/bin/sh
# Finds and deletes Azure objects of the selected azd environment that exist in Azure but not in its Terraform state.
# They make `azd provision` fail with "already exists": objects that outlive a deleted resource group, and objects
# whose creation Azure completed after Terraform recorded a failure. See infra/DEPLOY.md, section 7.1 ("already exists").
#   check                  read-only; exits 1 when something is left over
#   purge [--yes]          deletes what check lists (asks first unless --yes); never deletes the resource group
#   delete-untracked <id>  deletes one resource of the environment's resource group that the state does not track
# Names follow infra/main.tf: token = first 6 hex digits of sha1("<subscription>-<AZURE_ENV_NAME>-<AZURE_LOCATION>").
set -eu
cd "$(dirname "$0")/../.."

arm=https://management.azure.com
# azd prints "key not found" to stdout (exit 1), so discard the output of a failed lookup.
get() { _get_v=$(azd env get-value "$1" 2>/dev/null) || _get_v=; printf '%s\n' "$_get_v"; }
die() { echo "leftovers: $*" >&2; exit 1; }
sha1() { if command -v sha1sum >/dev/null 2>&1; then sha1sum; else shasum -a 1; fi; }
lower() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

env_name=$(get AZURE_ENV_NAME)
sub=$(get AZURE_SUBSCRIPTION_ID)
location=$(get AZURE_LOCATION)
[ -n "$env_name" ] && [ -n "$sub" ] && [ -n "$location" ] ||
  die "select an azd environment with AZURE_ENV_NAME, AZURE_SUBSCRIPTION_ID and AZURE_LOCATION set"
name=$(printf '%s' "$env_name" | tr -cd 'A-Za-z0-9-' | tr '[:upper:]' '[:lower:]')
token=$(printf '%s' "${sub}-${env_name}-${location}" | sha1 | cut -c1-6)
rg="rg-${name}"
rg_id="/subscriptions/${sub}/resourceGroups/${rg}"
banks="bank-a bank-b"

# mktemp creates files readable only by the owner; the state copy contains secrets and is removed on exit.
found=$(mktemp)
state=$(mktemp)
trap 'rm -f "$found" "$state"' EXIT

# Copies this environment's Terraform state: the remote blob when TFSTATE_STORAGE_ACCOUNT is set, otherwise the local
# file. A missing state (environment never provisioned) is empty, so everything found counts as left over.
load_state() {
  : >"$state"
  account=$(get TFSTATE_STORAGE_ACCOUNT)
  if [ -n "$account" ]; then
    tsub=$(get TFSTATE_SUBSCRIPTION_ID)
    container=$(get TFSTATE_CONTAINER)
    key=$(get TFSTATE_KEY)
    set -- --auth-mode login --subscription "${tsub:-$sub}" --account-name "$account" \
      --container-name "${container:-tfstate}" --name "${key:-${env_name}.tfstate}"
    exists=$(az storage blob exists "$@" --query exists -o tsv) || die "cannot read the remote Terraform state"
    if [ "$exists" = true ]; then
      az storage blob download "$@" --file "$state" --overwrite -o none || die "cannot read the remote Terraform state"
    fi
  elif [ -f ".azure/${env_name}/infra/terraform.tfstate" ]; then
    cat ".azure/${env_name}/infra/terraform.tfstate" >"$state"
  fi
}
tracked() { grep -Fqi -- "$1" "$state"; }

# GET an ARM path: 0 if it exists, 1 if Azure answers "not found", 2 for any other error.
arm_get() (
  err=$(mktemp)
  trap 'rm -f "$err"' EXIT
  if az rest --method get --url "${arm}$1?api-version=$2" -o none 2>"$err"; then return 0; fi
  if grep -Eq 'Not ?Found|could not be found|does not exist|No budget found' "$err"; then return 1; fi
  cat "$err" >&2
  return 2
)
# Sign-in, permission or network errors stop the script, so an unreadable object is never reported as absent.
arm_exists() {
  _rc=0
  arm_get "$1" "$2" || _rc=$?
  [ "$_rc" -le 1 ] || die "cannot read $1"
  return "$_rc"
}

# Records a leftover as: kind<TAB>ARM path or object id<TAB>api-version or display name.
add() { printf '%s\t%s\t%s\n' "$1" "$2" "$3" >>"$found"; }
# Adds an ARM object that exists but is not in the state (`state_id` is how azurerm records it, if different).
add_untracked() {
  state_id=${4:-$2}
  if ! tracked "\"${state_id}\"" && arm_exists "$2" "$3"; then add "$1" "$2" "$3"; fi
}

scan() {
  : >"$found"
  az account show --subscription "$sub" >/dev/null 2>&1 || die "sign in with 'az login' to subscription ${sub} first"
  load_state
  if [ "$(az group exists --subscription "$sub" -n "$rg")" = true ] && ! tracked "\"${rg_id}\""; then
    add resource-group "$rg_id" ""
  fi
  add_untracked policy-definition \
    "/subscriptions/${sub}/providers/Microsoft.Authorization/policyDefinitions/deny-non-regional-model-deployments-${token}" 2023-04-01
  add_untracked budget "${rg_id}/providers/Microsoft.Consumption/budgets/budget-${name}" 2023-05-01

  # Soft-deleted objects are never in the state; they block a new object with the same name until purged.
  ais="ais-${name}-${token}"
  add_untracked deleted-ai-services \
    "/subscriptions/${sub}/providers/Microsoft.CognitiveServices/locations/${location}/resourceGroups/${rg}/deletedAccounts/${ais}" 2024-10-01
  add_untracked deleted-api-management \
    "/subscriptions/${sub}/providers/Microsoft.ApiManagement/locations/${location}/deletedservices/apim-${name}-${token}" 2022-08-01

  # Diagnostic settings outlive deleted resources but can only be read once a resource with the same ID exists again.
  diag_targets="${rg_id}/providers/Microsoft.CognitiveServices/accounts/${ais}
${rg_id}/providers/Microsoft.Sql/servers/sql-${name}-fed-${token}/databases/federation"
  for bank in $banks; do
    short=$(printf '%s' "$bank" | tr -d '-')
    kv=$(printf 'kv-%s-%s-%s' "$short" "$token" "$name" | cut -c1-24)
    st=$(printf 'st%s%s%s' "$short" "$token" "$(printf '%s' "$name" | tr -d '-')" | cut -c1-24)
    add_untracked deleted-key-vault \
      "/subscriptions/${sub}/providers/Microsoft.KeyVault/locations/${location}/deletedVaults/${kv}" 2023-07-01
    diag_targets="${diag_targets}
${rg_id}/providers/Microsoft.KeyVault/vaults/${kv}
${rg_id}/providers/Microsoft.Storage/storageAccounts/${st}/blobServices/default
${rg_id}/providers/Microsoft.Sql/servers/sql-${name}-${bank}-${token}/databases/${bank}"
  done
  for target in $diag_targets; do
    add_untracked diagnostic-setting "${target}/providers/Microsoft.Insights/diagnosticSettings/diag" 2021-05-01-preview \
      "${target}|diag"
  done

  ids=$(az ad app list --filter "displayName eq 'app-${name}-factory'" --query '[].id' -o tsv)
  for id in $ids; do
    tracked "\"/applications/${id}\"" || add entra-application "$id" "app-${name}-factory"
  done
}

report() {
  if [ ! -s "$found" ]; then
    echo "leftovers: none for ${env_name} (token ${token}, ${rg})"
    return 0
  fi
  echo "leftovers: ${env_name} (token ${token}) has objects that its Terraform state does not track:"
  while IFS="$(printf '\t')" read -r kind id extra; do
    case "$kind" in
      entra-application) printf '  %-23s %s %s\n' "$kind" "$extra" "$id" ;;
      *) printf '  %-23s %s\n' "$kind" "$id" ;;
    esac
  done <"$found"
  return 1
}

purge() {
  me=$(az ad signed-in-user show --query id -o tsv 2>/dev/null || true)
  while IFS="$(printf '\t')" read -r kind id extra; do
    case "$kind" in
      resource-group)
        echo "leftovers: kept ${rg}; if nothing in it is needed, delete it with: az group delete -n ${rg} --yes" ;;
      deleted-key-vault)
        echo "leftovers: purging Key Vault ${id##*/} (can take several minutes)"
        az keyvault purge --subscription "$sub" --location "$location" -n "${id##*/}" ;;
      deleted-ai-services)
        echo "leftovers: purging AI Services ${id##*/}"
        az cognitiveservices account purge --subscription "$sub" -l "$location" -g "$rg" -n "${id##*/}" ;;
      deleted-api-management)
        echo "leftovers: purging API Management ${id##*/} (can take several minutes)"
        az apim deletedservice purge --subscription "$sub" --location "$location" --service-name "${id##*/}" ;;
      entra-application)
        if [ -n "$me" ] && [ -n "$(az ad app owner list --id "$id" --query "[?id=='${me}'].id" -o tsv)" ]; then
          az ad app delete --id "$id"
          echo "leftovers: deleted Entra application ${extra} (${id})"
        else
          echo "leftovers: kept Entra application ${extra} (${id}); you are not an owner"
        fi ;;
      *)
        az rest --method delete --url "${arm}${id}?api-version=${extra}" -o none
        echo "leftovers: deleted ${kind} ${id}" ;;
    esac
  done <"$found"
}

delete_untracked() {
  id=$1
  state_id=$id
  diag_name=
  case "$(lower "$id")" in
    *'|'*)
      diag_name=${id#*|}
      id="${id%%|*}/providers/Microsoft.Insights/diagnosticSettings/${diag_name}" ;;
    */providers/microsoft.insights/diagnosticsettings/*)
      diag_name=${id##*/}
      state_id="${id%/*/*/*/*}|${diag_name}" ;;
  esac
  if [ "$id" != "$state_id" ]; then
    case "$diag_name" in
      "" | *[!A-Za-z0-9_.-]*) die "invalid diagnostic setting name: ${diag_name}" ;;
    esac
  fi
  case "$(lower "$id")" in
    "$(lower "$rg_id")"/providers/*) ;;
    *) die "${id} is not a resource in ${rg_id}" ;;
  esac
  load_state
  if tracked "\"${state_id}\"" || tracked "\"${id}\""; then
    die "${id} is tracked by the Terraform state of ${env_name}; not deleting it"
  fi
  if [ -n "$diag_name" ]; then
    arm_exists "$id" 2021-05-01-preview || die "cannot read ${id}"
    az rest --method delete --url "${arm}${id}?api-version=2021-05-01-preview" -o none
  else
    az resource show --ids "$id" --query "[name, type, properties.provisioningState]" -o tsv || die "cannot read ${id}"
    az resource delete --ids "$id"
  fi
  echo "leftovers: deleted untracked ${id}"
}

case "${1:-}" in
  check) scan; report ;;
  purge)
    scan
    if report; then exit 0; fi
    if [ "${2:-}" != "--yes" ]; then
      printf 'Delete the objects above (the resource group is never deleted)? [y/N] '
      read -r answer
      [ "$answer" = y ] || [ "$answer" = Y ] || die "nothing deleted"
    fi
    purge
    scan
    report ;;
  delete-untracked)
    [ -n "${2:-}" ] || die "usage: $0 delete-untracked <resource id from the error>"
    delete_untracked "$2" ;;
  *) die "usage: $0 check | purge [--yes] | delete-untracked <resource id>" ;;
esac
