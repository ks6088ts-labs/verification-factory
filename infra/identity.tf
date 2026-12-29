# ------------------------------------------------------------------ managed identities (one per trust boundary)

resource "azurerm_user_assigned_identity" "bank_app" {
  for_each            = var.banks
  name                = "id-${local.name}-${each.key}-app"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  tags                = local.tags
}

# Opt-in (WORKER_IDENTITY=split): the worker that runs the agents gets its own identity instead of the portal's.
resource "azurerm_user_assigned_identity" "bank_worker" {
  for_each            = var.worker_identity == "split" ? var.banks : {}
  name                = "id-${local.name}-${each.key}-worker"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "bank_oracle" {
  for_each            = var.banks
  name                = "id-${local.name}-${each.key}-oracle"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "fed" {
  name                = "id-${local.name}-fed"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "eval" {
  name                = "id-${local.name}-eval"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  tags                = local.tags
}

locals {
  split_worker    = var.worker_identity == "split"
  worker_identity = { for b in keys(var.banks) : b => local.split_worker ? azurerm_user_assigned_identity.bank_worker[b] : azurerm_user_assigned_identity.bank_app[b] }
  all_identities = merge(
    { for k in keys(var.banks) : "${k}-app" => azurerm_user_assigned_identity.bank_app[k] },
    local.split_worker ? { for k in keys(var.banks) : "${k}-worker" => azurerm_user_assigned_identity.bank_worker[k] } : {},
    { for k in keys(var.banks) : "${k}-oracle" => azurerm_user_assigned_identity.bank_oracle[k] },
    { fed = azurerm_user_assigned_identity.fed, eval = azurerm_user_assigned_identity.eval },
  )
  # Hosted agent identities ("<bank>:<agent>:<client_id>:<principal_id>;..."), known only after the agents are deployed.
  hosted_agents = [for e in compact(split(";", var.hosted_agent_principals)) : { bank = split(":", e)[0], agent = split(":", e)[1], client_id = split(":", e)[2], principal_id = split(":", e)[3] }]
  # Only the hosted A2 agent submits probes to the oracle (and only to its own bank's oracle).
  hosted_agent_callers = { for b in keys(var.banks) : b => [for a in local.hosted_agents : { client_id = a.client_id, principal_id = a.principal_id } if a.bank == b && a.agent == "a2"] }
  # Every non-human principal; none of them can approve, accept or record a decision (auth.py).
  agent_principal_ids = join(",", concat([for v in local.all_identities : v.principal_id], [for a in local.hosted_agents : a.principal_id]))
}

# With a split worker identity both the portal and the worker need the bank database; Azure SQL has a single Entra
# admin, so it becomes a security group holding exactly these two identities.
resource "azuread_group" "bank_sql" {
  for_each         = local.split_worker ? var.banks : {}
  display_name     = "grp-${local.name}-${each.key}-sql"
  security_enabled = true
  owners           = [data.azuread_client_config.current.object_id]
  members          = [azurerm_user_assigned_identity.bank_app[each.key].principal_id, azurerm_user_assigned_identity.bank_worker[each.key].principal_id]
}

resource "azurerm_role_assignment" "acr_pull" {
  for_each             = local.all_identities
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = each.value.principal_id
}

resource "azurerm_role_assignment" "metrics_publisher" {
  for_each             = local.all_identities
  scope                = azurerm_application_insights.ai.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = each.value.principal_id
}

# ------------------------------------------------------------------ Entra application, app roles, assignments

data "azuread_client_config" "current" {}

locals {
  bank_role_kinds = {
    Operator       = { desc = "Starts runs and shares receipts", members = ["User"] }
    Auditor        = { desc = "Reviews and accepts/rejects evidence packages", members = ["User"] }
    ResilienceLead = { desc = "Issues/revokes SimPermits and confirms drill cleanup (never for own runs)", members = ["User"] }
    LegacyExpert   = { desc = "Confirms versioned legacy specifications before testing", members = ["User"] }
    Reader         = { desc = "Read-only access to the bank workspace", members = ["User", "Application"] }
  }
  app_roles = merge(
    { for pair in setproduct(keys(var.banks), keys(local.bank_role_kinds)) : "Bank.${pair[0]}.${pair[1]}" => { desc = "${var.banks[pair[0]].display_name}: ${local.bank_role_kinds[pair[1]].desc}", members = local.bank_role_kinds[pair[1]].members } },
    { for b in keys(var.banks) : "Ingest.${b}" => { desc = "${var.banks[b].display_name} portal identity: send receipts and metric windows", members = ["Application"] } },
    {
      "Federation.PMO"    = { desc = "Freezes wave snapshots", members = ["User"] }
      "Federation.CAB"    = { desc = "Records CAB decisions", members = ["User"] }
      "Federation.Reader" = { desc = "Reads federation readiness and monitoring", members = ["User", "Application"] }
      "Platform.Operator" = { desc = "Platform operations (no business approvals)", members = ["User"] }
    },
  )
}

resource "random_uuid" "app_role" {
  for_each = local.app_roles
}

resource "azuread_application" "factory" {
  display_name     = "app-${local.name}-factory"
  sign_in_audience = "AzureADMyOrg"
  owners           = [data.azuread_client_config.current.object_id]

  api {
    requested_access_token_version = 2
    oauth2_permission_scope {
      id                         = random_uuid.user_impersonation.result
      value                      = "user_impersonation"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Use the migration factory"
      admin_consent_description  = "Call the migration factory APIs as the signed-in user (roles still apply)."
      user_consent_display_name  = "Use the migration factory"
      user_consent_description   = "Call the migration factory APIs as you."
    }
  }

  dynamic "app_role" {
    for_each = local.app_roles
    content {
      id                   = random_uuid.app_role[app_role.key].result
      value                = app_role.key
      display_name         = app_role.key
      description          = app_role.value.desc
      allowed_member_types = app_role.value.members
      enabled              = true
    }
  }

  web {
    implicit_grant {
      id_token_issuance_enabled = true
    }
  }

  required_resource_access {
    resource_app_id = "00000003-0000-0000-c000-000000000000" # Microsoft Graph
    resource_access {
      id   = "e1fe6dd8-ba31-4d61-89e7-88639da4683d" # User.Read
      type = "Scope"
    }
  }

  lifecycle {
    ignore_changes = [web[0].redirect_uris, identifier_uris]
  }
}

resource "random_uuid" "user_impersonation" {}

# Lets operators call the APIs from the Azure CLI (az account get-access-token --scope api://<id>/user_impersonation).
resource "azuread_application_pre_authorized" "azure_cli" {
  application_id       = azuread_application.factory.id
  authorized_client_id = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"
  permission_ids       = [random_uuid.user_impersonation.result]
}

resource "azuread_application_identifier_uri" "factory" {
  application_id = azuread_application.factory.id
  identifier_uri = "api://${azuread_application.factory.client_id}"
}

resource "azuread_service_principal" "factory" {
  client_id                    = azuread_application.factory.client_id
  app_role_assignment_required = true
  owners                       = [data.azuread_client_config.current.object_id]
}

resource "azuread_application_password" "easy_auth" {
  application_id = azuread_application.factory.id
  display_name   = "container-apps-easy-auth"
  end_date       = timeadd(time_static.created.rfc3339, "4320h")
}

resource "time_static" "created" {}

data "azuread_user" "requester" {
  count               = var.requester_upn == "" ? 0 : 1
  user_principal_name = var.requester_upn
}

data "azuread_user" "approver" {
  count               = var.approver_upn == "" ? 0 : 1
  user_principal_name = var.approver_upn
}

data "azuread_user" "cab_member" {
  count               = var.cab_member_upn == "" ? 0 : 1
  user_principal_name = var.cab_member_upn
}

data "azuread_user" "legacy_expert" {
  count               = var.legacy_expert_upn == "" ? 0 : 1
  user_principal_name = var.legacy_expert_upn
}

locals {
  requester_roles  = var.requester_upn == "" ? [] : concat([for b in keys(var.banks) : "Bank.${b}.Operator"], ["Federation.PMO", "Platform.Operator", "Federation.Reader"])
  approver_roles   = var.approver_upn == "" ? [] : concat([for b in keys(var.banks) : "Bank.${b}.Auditor"], [for b in keys(var.banks) : "Bank.${b}.ResilienceLead"], ["Federation.CAB", "Federation.Reader"])
  cab_member_roles = var.cab_member_upn == "" ? [] : ["Federation.CAB", "Federation.Reader"]
  # No other role set contains LegacyExpert, so this set never duplicates an assignment.
  legacy_expert_roles = var.legacy_expert_upn == "" ? [] : [for b in keys(var.banks) : "Bank.${b}.LegacyExpert"]
  # With DEMO_SINGLE_USER one person may hold several role sets; Entra refuses a second identical (user, role) assignment.
  approver_only_roles   = [for r in local.approver_roles : r if !(lower(var.approver_upn) == lower(var.requester_upn) && contains(local.requester_roles, r))]
  cab_member_only_roles = [for r in local.cab_member_roles : r if !(lower(var.cab_member_upn) == lower(var.requester_upn) && contains(local.requester_roles, r)) && !(lower(var.cab_member_upn) == lower(var.approver_upn) && contains(local.approver_roles, r))]
  human_assignments = merge(
    { for r in local.requester_roles : "requester:${r}" => { principal = data.azuread_user.requester[0].object_id, role = r } },
    { for r in local.approver_only_roles : "approver:${r}" => { principal = data.azuread_user.approver[0].object_id, role = r } },
    { for r in local.cab_member_only_roles : "cab_member:${r}" => { principal = data.azuread_user.cab_member[0].object_id, role = r } },
    { for r in local.legacy_expert_roles : "legacy_expert:${r}" => { principal = data.azuread_user.legacy_expert[0].object_id, role = r } },
  )
  identity_assignments = merge(
    { for b in keys(var.banks) : "ingest:${b}" => { principal = azurerm_user_assigned_identity.bank_app[b].principal_id, role = "Ingest.${b}" } },
    { for b in keys(var.banks) : "reader:${b}" => { principal = azurerm_user_assigned_identity.bank_app[b].principal_id, role = "Bank.${b}.Reader" } },
    { for b in keys(var.banks) : "eval-reader:${b}" => { principal = azurerm_user_assigned_identity.eval.principal_id, role = "Bank.${b}.Reader" } },
    { "eval-fed-reader" = { principal = azurerm_user_assigned_identity.eval.principal_id, role = "Federation.Reader" } },
  )
}

resource "azuread_app_role_assignment" "humans" {
  for_each            = local.human_assignments
  app_role_id         = random_uuid.app_role[each.value.role].result
  principal_object_id = each.value.principal
  resource_object_id  = azuread_service_principal.factory.object_id
}

resource "azuread_app_role_assignment" "identities" {
  for_each            = local.identity_assignments
  app_role_id         = random_uuid.app_role[each.value.role].result
  principal_object_id = each.value.principal
  resource_object_id  = azuread_service_principal.factory.object_id
}
