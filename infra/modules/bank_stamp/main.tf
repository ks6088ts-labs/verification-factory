terraform {
  required_version = ">= 1.9"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
    azapi   = { source = "Azure/azapi", version = "~> 2.0" }
    time    = { source = "hashicorp/time", version = "~> 0.12" }
  }
}

variable "bank_id" { type = string }
variable "display_name" { type = string }
variable "participant_id" { type = string }
variable "env_name" { type = string }
variable "token" { type = string }
variable "location" { type = string }
variable "resource_group_name" { type = string }
variable "resource_group_id" { type = string }
variable "tags" { type = map(string) }
variable "pe_subnet_id" { type = string }
variable "dns_zone_ids" { type = map(string) }
variable "ip_rules" { type = list(string) }
variable "public_dataplane" { type = bool }
variable "cae_id" { type = string }
variable "cae_default_domain" { type = string }
variable "acr_server" { type = string }
variable "law_id" { type = string }
variable "app_identity" {
  type = object({ id = string, client_id = string, principal_id = string })
}
variable "oracle_identity" {
  type = object({ id = string, client_id = string, principal_id = string })
}
variable "worker_identity" {
  type        = object({ id = string, client_id = string, principal_id = string })
  description = "Identity of the worker job that runs the agents; equals app_identity unless WORKER_IDENTITY=split"
}
variable "worker_split" {
  type        = bool
  default     = false
  description = "True when worker_identity is a separate identity (static, so role-assignment keys are known at plan time)"
}
variable "sql_admin" {
  type        = object({ login = string, object_id = string })
  description = "Entra admin of the bank SQL server: the app identity, or a group of portal + worker identities when split"
}
variable "oracle_extra_callers" {
  type        = list(object({ client_id = string, principal_id = string }))
  default     = []
  description = "Hosted A2 agent identities of this bank allowed to call this bank's oracle (ADR-I08)"
}
variable "extra_env" {
  type        = map(string)
  default     = {}
  description = "Opt-in agent-platform settings (AGENT_HOST, FOUNDRY_PROJECT_ENDPOINT, DRILL_HOST, SANDBOX_*)"
}
variable "eval_principal_id" { type = string }
variable "deployer_principal_id" { type = string }
variable "fed_principal_id" { type = string }
variable "app_image" { type = string }
variable "oracle_image" { type = string }
variable "job_image" { type = string }
variable "auth" {
  type      = object({ client_id = string, secret = string, issuer = string, audience = string, tenant_id = string })
  sensitive = true
}
variable "common_env" { type = map(string) }
variable "fed_url" { type = string }
variable "allowed_client_apps" {
  type        = list(string)
  description = "Client app ids allowed to call the portal (Easy Auth allowedApplications)"
}
variable "eval_client_id" { type = string }

locals {
  tags     = merge(var.tags, { bank = var.display_name, participant = var.participant_id })
  short    = replace(var.bank_id, "-", "")
  portal   = "ca-${var.env_name}-${var.bank_id}-portal"
  oracle   = "ca-${var.env_name}-${var.bank_id}-oracle"
  job      = substr("caj-${local.short}-worker-${var.token}", 0, 32)
  st_name  = substr("st${local.short}${var.token}${replace(var.env_name, "-", "")}", 0, 24)
  kv_name  = substr("kv-${local.short}-${var.token}-${var.env_name}", 0, 24)
  sql_name = "sql-${var.env_name}-${var.bank_id}-${var.token}"
}

# ------------------------------------------------------------------ data stores (bank-internal)

resource "azurerm_mssql_server" "sql" {
  name                          = local.sql_name
  resource_group_name           = var.resource_group_name
  location                      = var.location
  version                       = "12.0"
  minimum_tls_version           = "1.2"
  public_network_access_enabled = false
  tags                          = local.tags
  # Entra-only. Only the bank's own data-plane identities (portal, and the worker when split) can log in.
  azuread_administrator {
    login_username              = var.sql_admin.login
    object_id                   = var.sql_admin.object_id
    azuread_authentication_only = true
  }
  # Microsoft Defender for SQL or an organisation policy may turn this on; do not turn it off again.
  lifecycle {
    ignore_changes = [express_vulnerability_assessment_enabled]
  }
}

resource "azurerm_mssql_database" "db" {
  name           = var.bank_id
  server_id      = azurerm_mssql_server.sql.id
  sku_name       = "Basic"
  max_size_gb    = 2
  zone_redundant = false
  tags           = local.tags
  short_term_retention_policy {
    retention_days = 7
  }
}

resource "azurerm_private_endpoint" "sql" {
  name                = "pe-sql-${var.bank_id}"
  location            = var.location
  resource_group_name = var.resource_group_name
  subnet_id           = var.pe_subnet_id
  tags                = local.tags
  private_service_connection {
    name                           = "sql"
    private_connection_resource_id = azurerm_mssql_server.sql.id
    subresource_names              = ["sqlServer"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "sql"
    private_dns_zone_ids = [var.dns_zone_ids["privatelink.database.windows.net"]]
  }
}

resource "azurerm_storage_account" "st" {
  name                            = local.st_name
  resource_group_name             = var.resource_group_name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  allow_nested_items_to_be_public = false
  public_network_access_enabled   = var.public_dataplane
  tags                            = local.tags
  network_rules {
    default_action = "Deny"
    ip_rules       = var.ip_rules
    bypass         = ["AzureServices"]
  }
  blob_properties {
    versioning_enabled = true # NFR-09 restore drills and evidence preservation
    delete_retention_policy {
      days = 7
    }
    container_delete_retention_policy {
      days = 7
    }
  }
  lifecycle {
    # Defender for Storage adds its data scanner as a resource instance rule; removing it would drift on every plan.
    ignore_changes = [network_rules[0].private_link_access]
  }
}

resource "azurerm_storage_container" "c" {
  for_each              = toset(["assets", "runs", "evidence"])
  name                  = each.value
  storage_account_id    = azurerm_storage_account.st.id
  container_access_type = "private"
}

resource "azurerm_storage_queue" "runs" {
  name               = "runs"
  storage_account_id = azurerm_storage_account.st.id
}

resource "azurerm_private_endpoint" "st" {
  for_each            = toset(["blob", "queue"])
  name                = "pe-st-${var.bank_id}-${each.value}"
  location            = var.location
  resource_group_name = var.resource_group_name
  subnet_id           = var.pe_subnet_id
  tags                = local.tags
  private_service_connection {
    name                           = each.value
    private_connection_resource_id = azurerm_storage_account.st.id
    subresource_names              = [each.value]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = each.value
    private_dns_zone_ids = [var.dns_zone_ids["privatelink.${each.value}.core.windows.net"]]
  }
}

# The worker writes run artifacts and sealed evidence; the portal only reads them.
resource "azurerm_role_assignment" "blob" {
  for_each             = azurerm_storage_container.c
  scope                = each.value.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = var.worker_identity.principal_id
}

resource "azurerm_role_assignment" "portal_blob_reader" {
  for_each             = var.worker_split ? azurerm_storage_container.c : {}
  scope                = each.value.id
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = var.app_identity.principal_id
}

moved {
  from = azurerm_role_assignment.queue["Storage Queue Data Message Sender"]
  to   = azurerm_role_assignment.queue["sender"]
}
moved {
  from = azurerm_role_assignment.queue["Storage Queue Data Message Processor"]
  to   = azurerm_role_assignment.queue["processor"]
}
moved {
  from = azurerm_role_assignment.queue["Storage Queue Data Reader"]
  to   = azurerm_role_assignment.queue["reader"]
}

# The portal enqueues runs; the worker (and its KEDA scaler) receives and deletes them.
resource "azurerm_role_assignment" "queue" {
  for_each = {
    sender    = { role = "Storage Queue Data Message Sender", principal = var.app_identity.principal_id }
    processor = { role = "Storage Queue Data Message Processor", principal = var.worker_identity.principal_id }
    reader    = { role = "Storage Queue Data Reader", principal = var.worker_identity.principal_id }
  }
  scope                = azurerm_storage_queue.runs.id
  role_definition_name = each.value.role
  principal_id         = each.value.principal
}

resource "azurerm_role_assignment" "deployer_blob_reader" {
  scope                = azurerm_storage_account.st.id
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = var.deployer_principal_id
}

resource "azurerm_key_vault" "kv" {
  name                          = local.kv_name
  location                      = var.location
  resource_group_name           = var.resource_group_name
  tenant_id                     = var.auth.tenant_id
  sku_name                      = "standard"
  rbac_authorization_enabled    = true
  purge_protection_enabled      = false
  soft_delete_retention_days    = 7
  public_network_access_enabled = var.public_dataplane
  tags                          = local.tags
  network_acls {
    default_action = "Deny"
    bypass         = "AzureServices"
    ip_rules       = var.ip_rules
  }
}

resource "azurerm_private_endpoint" "kv" {
  name                = "pe-kv-${var.bank_id}"
  location            = var.location
  resource_group_name = var.resource_group_name
  subnet_id           = var.pe_subnet_id
  tags                = local.tags
  private_service_connection {
    name                           = "kv"
    private_connection_resource_id = azurerm_key_vault.kv.id
    subresource_names              = ["vault"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "kv"
    private_dns_zone_ids = [var.dns_zone_ids["privatelink.vaultcore.azure.net"]]
  }
}

# Keys are created through the ARM management plane: org policy forces Key Vault to private-only, so no
# data-plane call from the deployer is needed. Key material never leaves the vault.
resource "azapi_resource" "key" {
  for_each  = toset(["evidence-signing", "receipt-signing"])
  type      = "Microsoft.KeyVault/vaults/keys@2023-07-01"
  name      = each.value
  parent_id = azurerm_key_vault.kv.id
  body = {
    properties = {
      kty       = "EC"
      curveName = "P-256"
      keyOps    = ["sign", "verify"]
    }
  }
  response_export_values = ["properties.keyUriWithVersion"]
}

locals {
  key_ids = { for k, v in azapi_resource.key : k => v.output.properties.keyUriWithVersion }
}

# Per-key signing rights: the worker seals evidence, the portal signs receipts. Neither can use the other's key.
resource "azurerm_role_assignment" "kv_crypto_user" {
  for_each             = { "evidence-signing" = var.worker_identity.principal_id, "receipt-signing" = var.app_identity.principal_id }
  scope                = "${azurerm_key_vault.kv.id}/keys/${each.key}"
  role_definition_name = "Key Vault Crypto User"
  principal_id         = each.value
  depends_on           = [azapi_resource.key]
}

# The federation may read the receipt public key (to verify) but cannot sign.
resource "azurerm_role_assignment" "fed_receipt_key_reader" {
  scope                = "${azurerm_key_vault.kv.id}/keys/receipt-signing"
  role_definition_name = "Key Vault Crypto Service Encryption User"
  principal_id         = var.fed_principal_id
  depends_on           = [azapi_resource.key]
}

resource "azurerm_monitor_diagnostic_setting" "kv" {
  name                       = "diag"
  target_resource_id         = azurerm_key_vault.kv.id
  log_analytics_workspace_id = var.law_id
  enabled_log { category = "AuditEvent" }
}

resource "azurerm_monitor_diagnostic_setting" "blob" {
  name                       = "diag"
  target_resource_id         = "${azurerm_storage_account.st.id}/blobServices/default"
  log_analytics_workspace_id = var.law_id
  enabled_log { category = "StorageRead" }
  enabled_log { category = "StorageWrite" }
  enabled_log { category = "StorageDelete" }
}

resource "azurerm_monitor_diagnostic_setting" "sqldb" {
  name                       = "diag"
  target_resource_id         = azurerm_mssql_database.db.id
  log_analytics_workspace_id = var.law_id
  enabled_log { category = "SQLSecurityAuditEvents" }
  enabled_log { category = "Errors" }
}

# ------------------------------------------------------------------ compute

locals {
  portal_fqdn = "${local.portal}.${var.cae_default_domain}"
  oracle_fqdn = "${local.oracle}.internal.${var.cae_default_domain}"
  bank_env = merge(var.common_env, var.extra_env, {
    BANK_ID              = var.bank_id
    PARTICIPANT_ID       = var.participant_id
    AZURE_CLIENT_ID      = var.app_identity.client_id
    SQL_SERVER_FQDN      = azurerm_mssql_server.sql.fully_qualified_domain_name
    SQL_DATABASE         = azurerm_mssql_database.db.name
    STORAGE_ACCOUNT_NAME = azurerm_storage_account.st.name
    STORAGE_QUEUE_NAME   = "runs"
    KEYVAULT_URL         = azurerm_key_vault.kv.vault_uri
    EVIDENCE_KEY_ID      = local.key_ids["evidence-signing"]
    RECEIPT_KEY_ID       = local.key_ids["receipt-signing"]
    EVIDENCE_TRUST_JSON  = jsonencode([{ kid = local.key_ids["evidence-signing"], issuer = "${var.bank_id}/evidence-signing" }])
    FED_URL              = var.fed_url
    ORACLE_URL           = "https://${local.oracle_fqdn}"
  })
}

resource "azurerm_container_app" "portal" {
  name                         = local.portal
  container_app_environment_id = var.cae_id
  resource_group_name          = var.resource_group_name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [var.app_identity.id]
  }
  registry {
    server   = var.acr_server
    identity = var.app_identity.id
  }
  secret {
    name  = "microsoft-provider-authentication-secret"
    value = var.auth.secret
  }
  ingress {
    external_enabled = true
    target_port      = 8000
    transport        = "auto"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }
  template {
    min_replicas = 1
    max_replicas = 3
    container {
      name   = "portal"
      image  = var.app_image
      cpu    = 0.5
      memory = "1Gi"
      dynamic "env" {
        for_each = merge(local.bank_env, { FACTORY_ROLE = "bank-portal", WORKER_JOB_RESOURCE_ID = "${var.resource_group_id}/providers/Microsoft.App/jobs/${local.job}" })
        content {
          name  = env.key
          value = env.value
        }
      }
    }
    http_scale_rule {
      name                = "http"
      concurrent_requests = "50"
    }
  }
  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }
}

resource "azurerm_container_app" "oracle" {
  name                         = local.oracle
  container_app_environment_id = var.cae_id
  resource_group_name          = var.resource_group_name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = var.bank_id == "bank-a" ? merge(local.tags, { "azd-service-name" = "oracle" }) : local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [var.oracle_identity.id]
  }
  registry {
    server   = var.acr_server
    identity = var.oracle_identity.id
  }
  secret {
    name  = "microsoft-provider-authentication-secret"
    value = var.auth.secret
  }
  ingress {
    external_enabled = false
    target_port      = 8000
    transport        = "auto"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }
  template {
    min_replicas = 1
    max_replicas = 2
    container {
      name   = "oracle"
      image  = var.oracle_image
      cpu    = 0.5
      memory = "1Gi"
      dynamic "env" {
        for_each = merge(var.common_env, { FACTORY_ROLE = "oracle", BANK_ID = var.bank_id, AZURE_CLIENT_ID = var.oracle_identity.client_id })
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }
  lifecycle {
    ignore_changes = [template[0].container[0].image, tags["azd-service-name"]]
  }
}

resource "azapi_resource" "worker" {
  type      = "Microsoft.App/jobs@2025-01-01"
  name      = local.job
  location  = var.location
  parent_id = var.resource_group_id
  tags      = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [var.worker_identity.id]
  }
  body = {
    properties = {
      environmentId       = var.cae_id
      workloadProfileName = "Consumption"
      configuration = {
        triggerType       = "Event"
        replicaTimeout    = 1800
        replicaRetryLimit = 1
        registries        = [{ server = var.acr_server, identity = var.worker_identity.id }]
        eventTriggerConfig = {
          parallelism            = 1
          replicaCompletionCount = 1
          scale = {
            minExecutions   = 0
            maxExecutions   = 3
            pollingInterval = 10
            rules = [{
              name     = "runs-queue"
              type     = "azure-queue"
              metadata = { accountName = azurerm_storage_account.st.name, queueName = "runs", queueLength = "1" }
              identity = var.worker_identity.id
            }]
          }
        }
      }
      template = {
        containers = [{
          name      = "worker"
          image     = var.job_image
          args      = ["worker", "--once"]
          resources = { cpu = 1, memory = "2Gi" }
          env       = [for k, v in merge(local.bank_env, { FACTORY_ROLE = "bank-worker", AZURE_CLIENT_ID = var.worker_identity.client_id }) : { name = k, value = v }]
        }]
      }
    }
  }
  lifecycle {
    ignore_changes = [body.properties.template.containers]
  }
  depends_on = [azurerm_role_assignment.queue]
}

resource "azurerm_role_assignment" "jobs_operator" {
  scope                = azapi_resource.worker.id
  role_definition_name = "Container Apps Jobs Operator"
  principal_id         = var.app_identity.principal_id
}

# ------------------------------------------------------------------ Easy Auth (Entra) — portals for humans, oracle for this bank's worker only

resource "azapi_resource" "portal_auth" {
  type      = "Microsoft.App/containerApps/authConfigs@2024-03-01"
  name      = "current"
  parent_id = azurerm_container_app.portal.id
  body = {
    properties = {
      platform = { enabled = true }
      globalValidation = {
        unauthenticatedClientAction = "RedirectToLoginPage"
        redirectToProvider          = "azureactivedirectory"
        excludedPaths               = ["/healthz", "/readyz"]
      }
      identityProviders = {
        azureActiveDirectory = {
          enabled = true
          registration = {
            clientId                = var.auth.client_id
            clientSecretSettingName = "microsoft-provider-authentication-secret"
            openIdIssuer            = var.auth.issuer
          }
          validation = {
            allowedAudiences           = [var.auth.audience, var.auth.client_id]
            defaultAuthorizationPolicy = { allowedApplications = var.allowed_client_apps }
          }
          login = { loginParameters = ["scope=openid profile email"] }
        }
      }
      login = { tokenStore = { enabled = false } }
    }
  }
}

resource "azapi_resource" "oracle_auth" {
  type      = "Microsoft.App/containerApps/authConfigs@2024-03-01"
  name      = "current"
  parent_id = azurerm_container_app.oracle.id
  body = {
    properties = {
      platform = { enabled = true }
      globalValidation = {
        unauthenticatedClientAction = "Return401"
        excludedPaths               = ["/healthz", "/readyz"]
      }
      identityProviders = {
        azureActiveDirectory = {
          enabled = true
          registration = {
            clientId     = var.auth.client_id
            openIdIssuer = var.auth.issuer
          }
          validation = {
            allowedAudiences = [var.auth.audience, var.auth.client_id]
            # Only this bank's worker, its portal identity (also used by operational jobs), the evaluation identity and
            # (opt-in) this bank's hosted A2 agent may call this oracle.
            defaultAuthorizationPolicy = {
              allowedPrincipals   = { identities = distinct(concat([var.worker_identity.principal_id, var.app_identity.principal_id, var.eval_principal_id], [for c in var.oracle_extra_callers : c.principal_id])) }
              allowedApplications = distinct(concat([var.worker_identity.client_id, var.app_identity.client_id, var.eval_client_id], [for c in var.oracle_extra_callers : c.client_id]))
            }
          }
        }
      }
    }
  }
}

output "portal_name" { value = azurerm_container_app.portal.name }
output "oracle_name" { value = azurerm_container_app.oracle.name }
output "portal_url" { value = "https://${local.portal_fqdn}" }
output "portal_fqdn" { value = local.portal_fqdn }
output "oracle_url" { value = "https://${local.oracle_fqdn}" }
output "job_name" { value = azapi_resource.worker.name }
output "sql_server" { value = azurerm_mssql_server.sql.name }
output "sql_database" { value = azurerm_mssql_database.db.name }
output "storage_account" { value = azurerm_storage_account.st.name }
output "bank_env" {
  description = "Non-secret runtime environment of this bank's data-plane identity (used by operational jobs)"
  value       = local.bank_env
}
output "probe_target" {
  value = {
    bank           = var.bank_id
    storage        = azurerm_storage_account.st.name
    sql_fqdn       = azurerm_mssql_server.sql.fully_qualified_domain_name
    sql_db         = azurerm_mssql_database.db.name
    receipt_key_id = local.key_ids["receipt-signing"]
    oracle_url     = "https://${local.oracle_fqdn}"
    participant_id = var.participant_id
  }
}
output "receipt_trust" {
  value = { participant_id = var.participant_id, bank_scope = var.bank_id, kid = local.key_ids["receipt-signing"] }
}
