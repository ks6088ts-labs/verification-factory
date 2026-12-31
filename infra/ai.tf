# Model inference. MODEL_PROCESSING decides where requests are processed: anywhere in the APAC data zone (default, synthetic
# data only) or in the deployment geography ("in-country", Regional Standard only). Policy denies Global types in both.
locals {
  models_in_country = var.model_processing == "in-country"
  models            = { for k, m in merge(var.models, var.candidate_models) : k => m if !local.models_in_country || m.sku == "Standard" }
}

resource "azurerm_cognitive_account" "ai" {
  name                          = "ais-${local.name}-${local.token}"
  location                      = var.location
  resource_group_name           = azurerm_resource_group.rg.name
  kind                          = "AIServices"
  sku_name                      = "S0"
  custom_subdomain_name         = "ais-${local.name}-${local.token}"
  local_auth_enabled            = false
  public_network_access_enabled = local.public_dataplane
  tags                          = local.tags
  # Opt-in Foundry projects for hosted agents (agents.tf); unset (unchanged) by default.
  project_management_enabled = local.foundry_hosted ? true : null

  dynamic "identity" {
    for_each = local.foundry_hosted ? [1] : []
    content {
      type = "SystemAssigned"
    }
  }

  # Hosted-agent egress through this VNet (agents.tf). Changing it on an existing account may force replacement.
  dynamic "network_injection" {
    for_each = local.foundry_hosted ? [1] : []
    content {
      scenario  = "agent"
      subnet_id = azurerm_subnet.agents[0].id
    }
  }

  network_acls {
    default_action = "Deny"
    ip_rules       = local.ip_rules
  }
}

resource "azurerm_cognitive_deployment" "models" {
  for_each             = local.models
  name                 = each.key
  cognitive_account_id = azurerm_cognitive_account.ai.id
  model {
    format  = "OpenAI"
    name    = each.key
    version = each.value.version
  }
  sku {
    name     = each.value.sku
    capacity = each.value.capacity
  }
  version_upgrade_option = "NoAutoUpgrade" # model changes go through evaluation (US-21)
  rai_policy_name        = local.guardrails ? azurerm_cognitive_account_rai_policy.prompt_shields[0].name : null
  depends_on             = [time_sleep.policy_propagation]
}

resource "azurerm_private_endpoint" "ai" {
  name                = "pe-ais-${local.name}"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  subnet_id           = azurerm_subnet.pe.id
  tags                = local.tags
  private_service_connection {
    name                           = "ais"
    private_connection_resource_id = azurerm_cognitive_account.ai.id
    subresource_names              = ["account"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "ais"
    private_dns_zone_ids = [azurerm_private_dns_zone.zones["privatelink.openai.azure.com"].id, azurerm_private_dns_zone.zones["privatelink.cognitiveservices.azure.com"].id, azurerm_private_dns_zone.zones["privatelink.services.ai.azure.com"].id]
  }
  # The account rejects private endpoint connection updates while a deployment or project changes it
  # (RequestConflict: "provisioning state is not terminal"), leaving an endpoint that Terraform did not record.
  depends_on = [azurerm_cognitive_deployment.models, azurerm_cognitive_account_project.bank]
}

locals {
  ai_users = merge(
    { for k in keys(var.banks) : k => azurerm_user_assigned_identity.bank_app[k].principal_id },
    local.split_worker ? { for k in keys(var.banks) : "${k}-worker" => azurerm_user_assigned_identity.bank_worker[k].principal_id } : {},
    { fed = azurerm_user_assigned_identity.fed.principal_id, eval = azurerm_user_assigned_identity.eval.principal_id, deployer = var.principal_id },
  )
}

resource "azurerm_role_assignment" "ai_user" {
  for_each             = local.ai_users
  scope                = azurerm_cognitive_account.ai.id
  role_definition_name = "Cognitive Services OpenAI User"
  principal_id         = each.value
}

resource "azurerm_monitor_diagnostic_setting" "ai" {
  name                       = "diag"
  target_resource_id         = azurerm_cognitive_account.ai.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.law.id
  enabled_log { category_group = "audit" }
  enabled_metric { category = "AllMetrics" }
}
