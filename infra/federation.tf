locals {
  fed_portal_name = "ca-${local.name}-fed-portal"
  fed_portal_fqdn = "${local.fed_portal_name}.${azurerm_container_app_environment.cae.default_domain}"
  participants    = [for k, v in var.banks : { participant_id = v.participant_id, bank_scope = k, display_name = v.display_name }]

  deployment_profile = {
    profile_id             = "JP-${var.environment_name}"
    country                = var.country
    storage_location       = var.location
    inference_location     = var.location
    evaluation_location    = var.location
    log_location           = var.location
    recovery_location      = var.location
    approved_services      = ["containerapps", "sql", "storage", "keyvault", local.models_in_country ? "aiservices-regional" : "aiservices-apac-datazone", "appinsights"]
    model_deployment_types = local.models_in_country ? ["Standard"] : ["Standard", "DataZoneStandard"]
    model_processing_scope = local.models_in_country ? "in-country" : "apac-datazone"
    data_classification    = local.tags["data"]
    compliance_record_id   = "CR-${var.environment_name}-mvp"
    valid_until            = "2027-03-31T00:00:00Z"
  }

  kit_trust = {
    publishers = [{
      publisher_id     = "consortium-kit-publisher"
      kid              = var.kit_publisher_kid
      public_key_pem   = base64decode(var.kit_publisher_public_key_b64)
      allowed_builders = compact(["azd:${var.environment_name}", var.github_repo == "" ? "" : "github:${var.github_repo}/.github/workflows/*.yml@refs/heads/main"])
    }]
    allowed_kit_versions = ["1.*"]
  }

  common_env = merge({
    FACTORY_ENV                           = "azure"
    AZURE_TENANT_ID                       = local.tenant_id
    APPLICATIONINSIGHTS_CONNECTION_STRING = azurerm_application_insights.ai.connection_string
    FACTORY_COUNTRY                       = var.country
    FACTORY_REGION                        = var.location
    AUTH_CLIENT_ID                        = azuread_application.factory.client_id
    AUTH_AUDIENCE                         = "api://${azuread_application.factory.client_id}"
    KIT_TRUST_JSON                        = jsonencode(local.kit_trust)
    DEPLOYMENT_PROFILE_JSON               = jsonencode(local.deployment_profile)
    AGENT_PRINCIPAL_IDS                   = local.agent_principal_ids
    PARTICIPANTS_JSON                     = jsonencode(local.participants)
    AOAI_ENDPOINT                         = local.aoai_endpoint # the AI gateway when AI_GATEWAY is set (ai_gateway.tf)
    AOAI_DEPLOYMENTS                      = join(",", keys(local.models))
    FACTORY_DEFAULT_MODEL                 = local.models_in_country ? "gpt-4.1-mini" : ""
    FORWARDED_ALLOW_IPS                   = join(",", azurerm_subnet.cae.address_prefixes) # only the environment's ingress may set X-Forwarded-*
    }, var.runtime_policy != "" ? { FACTORY_RUNTIME_POLICY = var.runtime_policy } : {},    # opt-in (ADR-I07)
  var.demo_single_user == "on" ? { FACTORY_DEMO_SINGLE_USER = "true" } : {})               # demo-only SoD waiver

  # Easy Auth accepts tokens only from these client applications: the portal itself (browser sign-in), the Azure CLI
  # (operators), and the platform's managed identities. Authorisation still happens per app role in the application.
  allowed_client_apps = concat(
    [azuread_application.factory.client_id, "04b07795-8ddb-461a-bbee-02f9e1bf7b46"],
    [for v in local.all_identities : v.client_id],
  )

  auth = {
    client_id = azuread_application.factory.client_id
    secret    = azuread_application_password.easy_auth.value
    issuer    = local.openid_issuer
    audience  = "api://${azuread_application.factory.client_id}"
    tenant_id = local.tenant_id
  }
}

# ------------------------------------------------------------------ bank stamps

module "bank" {
  source   = "./modules/bank_stamp"
  for_each = var.banks

  bank_id               = each.key
  display_name          = each.value.display_name
  participant_id        = each.value.participant_id
  env_name              = local.name
  token                 = local.token
  location              = var.location
  resource_group_name   = azurerm_resource_group.rg.name
  resource_group_id     = azurerm_resource_group.rg.id
  tags                  = local.tags
  pe_subnet_id          = azurerm_subnet.pe.id
  dns_zone_ids          = { for k, v in azurerm_private_dns_zone.zones : k => v.id }
  ip_rules              = local.ip_rules
  public_dataplane      = local.public_dataplane
  cae_id                = azurerm_container_app_environment.cae.id
  cae_default_domain    = azurerm_container_app_environment.cae.default_domain
  acr_server            = azurerm_container_registry.acr.login_server
  law_id                = azurerm_log_analytics_workspace.law.id
  app_identity          = { id = azurerm_user_assigned_identity.bank_app[each.key].id, client_id = azurerm_user_assigned_identity.bank_app[each.key].client_id, principal_id = azurerm_user_assigned_identity.bank_app[each.key].principal_id }
  worker_split          = local.split_worker
  worker_identity       = { id = local.worker_identity[each.key].id, client_id = local.worker_identity[each.key].client_id, principal_id = local.worker_identity[each.key].principal_id }
  sql_admin             = local.split_worker ? { login = azuread_group.bank_sql[each.key].display_name, object_id = azuread_group.bank_sql[each.key].object_id } : { login = "id-${each.key}-app", object_id = azurerm_user_assigned_identity.bank_app[each.key].principal_id }
  oracle_extra_callers  = local.hosted_agent_callers[each.key]
  extra_env             = local.agent_platform_env[each.key]
  oracle_identity       = { id = azurerm_user_assigned_identity.bank_oracle[each.key].id, client_id = azurerm_user_assigned_identity.bank_oracle[each.key].client_id, principal_id = azurerm_user_assigned_identity.bank_oracle[each.key].principal_id }
  eval_principal_id     = azurerm_user_assigned_identity.eval.principal_id
  deployer_principal_id = var.principal_id
  fed_principal_id      = azurerm_user_assigned_identity.fed.principal_id
  app_image             = local.app_image
  oracle_image          = local.oracle_image
  job_image             = local.app_job_image
  auth                  = local.auth
  common_env            = local.common_env
  fed_url               = "https://${local.fed_portal_fqdn}"
  allowed_client_apps   = local.allowed_client_apps
  eval_client_id        = azurerm_user_assigned_identity.eval.client_id

  depends_on = [azurerm_role_assignment.acr_pull, azurerm_private_dns_zone_virtual_network_link.links]
}

# ------------------------------------------------------------------ federation control plane

resource "azurerm_mssql_server" "fed" {
  name                          = "sql-${local.name}-fed-${local.token}"
  resource_group_name           = azurerm_resource_group.rg.name
  location                      = var.location
  version                       = "12.0"
  minimum_tls_version           = "1.2"
  public_network_access_enabled = false
  tags                          = local.tags
  azuread_administrator {
    login_username              = "id-fed"
    object_id                   = azurerm_user_assigned_identity.fed.principal_id
    azuread_authentication_only = true
  }
  # Microsoft Defender for SQL or an organisation policy may turn this on; do not turn it off again.
  lifecycle {
    ignore_changes = [express_vulnerability_assessment_enabled]
  }
}

resource "azurerm_mssql_database" "fed" {
  name        = "federation"
  server_id   = azurerm_mssql_server.fed.id
  sku_name    = "S1"
  max_size_gb = 10
  tags        = local.tags
  short_term_retention_policy {
    retention_days = 7
  }
}

resource "azurerm_private_endpoint" "fed_sql" {
  name                = "pe-sql-fed"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  subnet_id           = azurerm_subnet.pe.id
  tags                = local.tags
  private_service_connection {
    name                           = "sql"
    private_connection_resource_id = azurerm_mssql_server.fed.id
    subresource_names              = ["sqlServer"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "sql"
    private_dns_zone_ids = [azurerm_private_dns_zone.zones["privatelink.database.windows.net"].id]
  }
}

resource "azurerm_monitor_diagnostic_setting" "fed_sql" {
  name                       = "diag"
  target_resource_id         = azurerm_mssql_database.fed.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.law.id
  enabled_log { category = "SQLSecurityAuditEvents" }
  enabled_log { category = "Errors" }
}

locals {
  fed_env = merge(local.common_env, {
    AZURE_CLIENT_ID    = azurerm_user_assigned_identity.fed.client_id
    SQL_SERVER_FQDN    = azurerm_mssql_server.fed.fully_qualified_domain_name
    SQL_DATABASE       = azurerm_mssql_database.fed.name
    RECEIPT_TRUST_JSON = jsonencode([for b in module.bank : b.receipt_trust])
  })
}

resource "azurerm_container_app" "fed_portal" {
  name                         = local.fed_portal_name
  container_app_environment_id = azurerm_container_app_environment.cae.id
  resource_group_name          = azurerm_resource_group.rg.name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = merge(local.tags, { "azd-service-name" = "app" })

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.fed.id]
  }
  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.fed.id
  }
  secret {
    name  = "microsoft-provider-authentication-secret"
    value = azuread_application_password.easy_auth.value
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
      image  = local.app_image
      cpu    = 0.5
      memory = "1Gi"
      dynamic "env" {
        for_each = merge(local.fed_env, { FACTORY_ROLE = "fed-portal" })
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }
  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }
  depends_on = [azurerm_role_assignment.acr_pull]
}

resource "azurerm_container_app" "fed_monitor" {
  name                         = "ca-${local.name}-fed-monitor"
  container_app_environment_id = azurerm_container_app_environment.cae.id
  resource_group_name          = azurerm_resource_group.rg.name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.fed.id]
  }
  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.fed.id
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
    # Exactly one replica: the monitor is a single deterministic evaluator (independent of CI schedules).
    min_replicas = 1
    max_replicas = 1
    container {
      name   = "monitor"
      image  = local.app_image
      cpu    = 0.5
      memory = "1Gi"
      dynamic "env" {
        for_each = merge(local.fed_env, { FACTORY_ROLE = "fed-monitor" })
        content {
          name  = env.key
          value = env.value
        }
      }
      # /readyz returns 503 when the deterministic monitor has not ticked within its freshness limit; restart it.
      # Only with the real image (the provisioning placeholder does not serve /readyz).
      dynamic "liveness_probe" {
        for_each = var.app_image != "" ? [1] : []
        content {
          transport               = "HTTP"
          port                    = 8000
          path                    = "/readyz"
          initial_delay           = 30
          interval_seconds        = 15
          failure_count_threshold = 4
        }
      }
    }
  }
  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }
  depends_on = [azurerm_role_assignment.acr_pull]
}

resource "azapi_resource" "fed_portal_auth" {
  type      = "Microsoft.App/containerApps/authConfigs@2024-03-01"
  name      = "current"
  parent_id = azurerm_container_app.fed_portal.id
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
            clientId                = azuread_application.factory.client_id
            clientSecretSettingName = "microsoft-provider-authentication-secret"
            openIdIssuer            = local.openid_issuer
          }
          validation = {
            allowedAudiences           = ["api://${azuread_application.factory.client_id}", azuread_application.factory.client_id]
            defaultAuthorizationPolicy = { allowedApplications = local.allowed_client_apps }
          }
          login = { loginParameters = ["scope=openid profile email"] }
        }
      }
      login = { tokenStore = { enabled = false } }
    }
  }
}

resource "azuread_application_redirect_uris" "portals" {
  application_id = azuread_application.factory.id
  type           = "Web"
  redirect_uris  = concat(["https://${local.fed_portal_fqdn}/.auth/login/aad/callback"], [for b in module.bank : "https://${b.portal_fqdn}/.auth/login/aad/callback"])
}
