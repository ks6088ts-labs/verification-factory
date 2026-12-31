# ------------------------------------------------------------------ evaluation job and evidence store (synthetic results only)

resource "azurerm_storage_account" "ops" {
  name                            = substr("stops${local.token}${replace(local.name, "-", "")}", 0, 24)
  resource_group_name             = azurerm_resource_group.rg.name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  allow_nested_items_to_be_public = false
  public_network_access_enabled   = local.public_dataplane
  tags                            = local.tags
  network_rules {
    default_action = "Deny"
    ip_rules       = local.ip_rules
    bypass         = ["AzureServices"]
  }
  lifecycle {
    # Defender for Storage adds its data scanner as a resource instance rule; removing it would drift on every plan.
    ignore_changes = [network_rules[0].private_link_access]
  }
}

resource "azurerm_storage_container" "eval" {
  name                  = "eval-results"
  storage_account_id    = azurerm_storage_account.ops.id
  container_access_type = "private"
}

resource "azurerm_private_endpoint" "ops" {
  name                = "pe-st-ops-blob"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  subnet_id           = azurerm_subnet.pe.id
  tags                = local.tags
  private_service_connection {
    name                           = "blob"
    private_connection_resource_id = azurerm_storage_account.ops.id
    subresource_names              = ["blob"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "blob"
    private_dns_zone_ids = [azurerm_private_dns_zone.zones["privatelink.blob.core.windows.net"].id]
  }
}

resource "azurerm_role_assignment" "ops_eval" {
  scope                = azurerm_storage_container.eval.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.eval.principal_id
}

resource "azurerm_role_assignment" "ops_deployer" {
  scope                = azurerm_storage_account.ops.id
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = var.principal_id
}

locals {
  eval_job_name = substr("caj-eval-${local.token}-${local.name}", 0, 32)
}

# The evaluation job runs the oracle image (contains the answer keys); agents under test never see them.
resource "azapi_resource" "eval_job" {
  type      = "Microsoft.App/jobs@2025-01-01"
  name      = local.eval_job_name
  location  = var.location
  parent_id = azurerm_resource_group.rg.id
  tags      = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.eval.id]
  }
  body = {
    properties = {
      environmentId       = azurerm_container_app_environment.cae.id
      workloadProfileName = "Consumption"
      configuration = {
        triggerType         = "Manual"
        replicaTimeout      = 7200
        replicaRetryLimit   = 0
        registries          = [{ server = azurerm_container_registry.acr.login_server, identity = azurerm_user_assigned_identity.eval.id }]
        manualTriggerConfig = { parallelism = 1, replicaCompletionCount = 1 }
      }
      template = {
        containers = [{
          name      = "eval"
          image     = local.eval_job_image
          args      = ["eval", "all", "--out", "/tmp/evidence"]
          resources = { cpu = 2, memory = "4Gi" }
          env = [for k, v in merge(local.common_env, {
            FACTORY_ROLE             = "eval"
            AZURE_CLIENT_ID          = azurerm_user_assigned_identity.eval.client_id
            OPS_STORAGE_ACCOUNT_NAME = azurerm_storage_account.ops.name
            OPS_CONTAINER            = "eval-results"
            PORTAL_URLS_JSON         = jsonencode(merge({ for k, b in module.bank : k => b.portal_url }, { federation = "https://${local.fed_portal_fqdn}" }))
            ORACLE_URLS_JSON         = jsonencode({ for k, b in module.bank : k => b.oracle_url })
            FED_URL                  = "https://${local.fed_portal_fqdn}"
          }) : { name = k, value = v }]
        }]
      }
    }
  }
  lifecycle {
    ignore_changes = [body.properties.template.containers]
  }
  depends_on = [azurerm_role_assignment.acr_pull]
}

# ------------------------------------------------------------------ GitHub Actions OIDC (no secrets in GitHub)

resource "azurerm_user_assigned_identity" "github" {
  count               = var.github_repo == "" ? 0 : 1
  name                = "id-${local.name}-github"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  tags                = local.tags
}

resource "azurerm_federated_identity_credential" "github" {
  count               = var.github_repo == "" ? 0 : 1
  name                = "github-${local.name}"
  resource_group_name = azurerm_resource_group.rg.name
  parent_id           = azurerm_user_assigned_identity.github[0].id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = "https://token.actions.githubusercontent.com"
  subject             = "repo:${var.github_repo}:environment:capstone-${var.environment_name}"
}

locals {
  github_roles = var.github_repo == "" ? {} : {
    reader        = { scope = azurerm_resource_group.rg.id, role = "Reader" }
    acrpush       = { scope = azurerm_container_registry.acr.id, role = "AcrPush" }
    aca           = { scope = azurerm_resource_group.rg.id, role = "Container Apps Contributor" }
    jobs_operator = { scope = azurerm_resource_group.rg.id, role = "Container Apps Jobs Operator" }
  }
}

resource "azurerm_role_assignment" "github" {
  for_each             = local.github_roles
  scope                = each.value.scope
  role_definition_name = each.value.role
  principal_id         = azurerm_user_assigned_identity.github[0].principal_id
}

# ------------------------------------------------------------------ operational evidence jobs (manual, IaC-defined)
# Cross-scope probe: runs under Bank-A's data-plane identity against Bank-B's resources (EV-ACCESS-CLOUD).
# Restore check: runs against "<bank>-restored" after a point-in-time restore drill (NFR-09).

locals {
  ops_jobs = {
    "probe-a" = {
      bank = "bank-a"
      args = ["probe", "cross-scope"]
      env  = { PROBE_TARGET_JSON = jsonencode(module.bank["bank-b"].probe_target) }
    }
    "restore-a" = {
      bank = "bank-a"
      args = ["restore-check", "--scope", "bank"]
      env  = { SQL_DATABASE = "bank-a-restored" }
    }
  }
}

resource "azapi_resource" "ops_job" {
  for_each  = local.ops_jobs
  type      = "Microsoft.App/jobs@2025-01-01"
  name      = substr("caj-${each.key}-${local.token}-${local.name}", 0, 32)
  location  = var.location
  parent_id = azurerm_resource_group.rg.id
  tags      = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.bank_app[each.value.bank].id]
  }
  body = {
    properties = {
      environmentId       = azurerm_container_app_environment.cae.id
      workloadProfileName = "Consumption"
      configuration = {
        triggerType         = "Manual"
        replicaTimeout      = 900
        replicaRetryLimit   = 0
        registries          = [{ server = azurerm_container_registry.acr.login_server, identity = azurerm_user_assigned_identity.bank_app[each.value.bank].id }]
        manualTriggerConfig = { parallelism = 1, replicaCompletionCount = 1 }
      }
      template = {
        containers = [{
          name      = "ops"
          image     = local.app_job_image
          args      = each.value.args
          resources = { cpu = 0.5, memory = "1Gi" }
          env       = [for k, v in merge(module.bank[each.value.bank].bank_env, { FACTORY_ROLE = "bank-worker" }, each.value.env) : { name = k, value = v }]
        }]
      }
    }
  }
  lifecycle {
    ignore_changes = [body.properties.template.containers]
  }
  depends_on = [azurerm_role_assignment.acr_pull]
}

# Monitoring replay on Azure SQL (EV-MONITOR-CLOUD). Runs as the federation identity, which administers that server, but
# only against a scratch database: the command refuses any name that does not end with -bench. The operator creates the
# scratch database before the run and deletes it afterwards, so none exists in the steady state.
resource "azapi_resource" "monitor_bench_job" {
  type      = "Microsoft.App/jobs@2025-01-01"
  name      = substr("caj-monbench-${local.token}-${local.name}", 0, 32)
  location  = var.location
  parent_id = azurerm_resource_group.rg.id
  tags      = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.fed.id]
  }
  body = {
    properties = {
      environmentId       = azurerm_container_app_environment.cae.id
      workloadProfileName = "Consumption"
      configuration = {
        triggerType         = "Manual"
        replicaTimeout      = 900
        replicaRetryLimit   = 0
        registries          = [{ server = azurerm_container_registry.acr.login_server, identity = azurerm_user_assigned_identity.fed.id }]
        manualTriggerConfig = { parallelism = 1, replicaCompletionCount = 1 }
      }
      template = {
        containers = [{
          name      = "ops"
          image     = local.app_job_image
          args      = ["eval", "monitor-cloud", "--out", "/tmp/evidence"]
          resources = { cpu = 1, memory = "2Gi" }
          env       = [for k, v in merge(local.fed_env, { FACTORY_ROLE = "eval", SQL_DATABASE = "${azurerm_mssql_database.fed.name}-bench" }) : { name = k, value = v }]
        }]
      }
    }
  }
  lifecycle {
    ignore_changes = [body.properties.template.containers]
  }
  depends_on = [azurerm_role_assignment.acr_pull]
}
