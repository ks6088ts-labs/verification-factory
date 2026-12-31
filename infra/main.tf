data "azurerm_client_config" "current" {}
data "azurerm_subscription" "current" {}

locals {
  token = substr(sha1("${data.azurerm_subscription.current.subscription_id}-${var.environment_name}-${var.location}"), 0, 6)
  name  = lower(replace(var.environment_name, "/[^a-zA-Z0-9-]/", ""))
  # Default tags for every Azure resource. Edit default_tags.json, which scripts/azd/tfstate.sh also reads.
  default_tags = jsondecode(file("${path.module}/default_tags.json"))
  tags = merge(local.default_tags, {
    "azd-env-name" = var.environment_name
    "workload"     = "migration-resilience-factory"
    "data"         = "synthetic-only"
  })
  ip_rules          = var.operator_ip == "" ? [] : [var.operator_ip]
  public_dataplane  = var.operator_ip != ""
  app_image         = var.app_image != "" ? var.app_image : "mcr.microsoft.com/k8se/quickstart:latest"
  oracle_image      = var.oracle_image != "" ? var.oracle_image : "mcr.microsoft.com/k8se/quickstart:latest"
  job_placeholder   = "mcr.microsoft.com/k8se/quickstart-jobs:latest"
  app_job_image     = var.app_image != "" ? var.app_image : local.job_placeholder
  eval_job_image    = var.oracle_image != "" ? var.oracle_image : local.job_placeholder
  tenant_id         = data.azurerm_client_config.current.tenant_id
  openid_issuer     = "https://login.microsoftonline.com/${data.azurerm_client_config.current.tenant_id}/v2.0"
  privatelink_zones = concat(["privatelink.blob.core.windows.net", "privatelink.queue.core.windows.net", "privatelink.vaultcore.azure.net", "privatelink.database.windows.net", "privatelink.openai.azure.com", "privatelink.cognitiveservices.azure.com", "privatelink.services.ai.azure.com"], var.ai_gateway != "" ? ["privatelink.azure-api.net"] : [])
}

resource "azurerm_resource_group" "rg" {
  name     = "rg-${local.name}"
  location = var.location
  tags     = local.tags
}

# ------------------------------------------------------------------ observability

resource "azurerm_log_analytics_workspace" "law" {
  name                = "log-${local.name}-${local.token}"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = local.tags
}

resource "azurerm_application_insights" "ai" {
  name                         = "appi-${local.name}-${local.token}"
  location                     = var.location
  resource_group_name          = azurerm_resource_group.rg.name
  workspace_id                 = azurerm_log_analytics_workspace.law.id
  application_type             = "web"
  local_authentication_enabled = false # ingestion only with Entra ID (managed identities)
  tags                         = local.tags
}

# ------------------------------------------------------------------ registry (code images only, no data)

resource "azurerm_container_registry" "acr" {
  name                   = "cr${replace(local.name, "-", "")}${local.token}"
  resource_group_name    = azurerm_resource_group.rg.name
  location               = var.location
  sku                    = "Standard"
  admin_enabled          = false
  anonymous_pull_enabled = false
  tags                   = local.tags
}

resource "azurerm_role_assignment" "acr_push_deployer" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPush"
  principal_id         = var.principal_id
}

# ------------------------------------------------------------------ network

resource "azurerm_virtual_network" "vnet" {
  name                = "vnet-${local.name}"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  address_space       = ["10.60.0.0/16"]
  tags                = local.tags
}

resource "azurerm_subnet" "cae" {
  name                 = "snet-cae"
  resource_group_name  = azurerm_resource_group.rg.name
  virtual_network_name = azurerm_virtual_network.vnet.name
  address_prefixes     = ["10.60.0.0/23"]
  delegation {
    name = "aca"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_subnet" "pe" {
  name                              = "snet-pe"
  resource_group_name               = azurerm_resource_group.rg.name
  virtual_network_name              = azurerm_virtual_network.vnet.name
  address_prefixes                  = ["10.60.2.0/24"]
  private_endpoint_network_policies = "Enabled"
}

resource "azurerm_network_security_group" "cae" {
  name                = "nsg-cae-${local.name}"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  tags                = local.tags
}

locals {
  # Outbound allow-list per "Securing a virtual network in Azure Container Apps" (workload profiles).
  egress_rules = var.egress_lockdown ? {
    "allow-mcr"        = { p = 100, dst = "MicrosoftContainerRegistry", port = "443" }
    "allow-afd-fp"     = { p = 110, dst = "AzureFrontDoor.FirstParty", port = "443" }
    "allow-aad"        = { p = 120, dst = "AzureActiveDirectory", port = "443" }
    "allow-monitor"    = { p = 130, dst = "AzureMonitor", port = "443" }
    "allow-acr"        = { p = 140, dst = "AzureContainerRegistry", port = "443" }
    "allow-storage-rg" = { p = 150, dst = "Storage.${var.location == "japaneast" ? "JapanEast" : title(var.location)}", port = "443" }
    "allow-arm"        = { p = 160, dst = "AzureResourceManager", port = "443" } # portal starts worker jobs (fallback trigger)
    "allow-vnet"       = { p = 170, dst = "VirtualNetwork", port = "*" }         # private endpoints (SQL, Storage, KV, AI)
  } : {}
}

resource "azurerm_network_security_rule" "egress" {
  for_each                    = local.egress_rules
  name                        = each.key
  priority                    = each.value.p
  direction                   = "Outbound"
  access                      = "Allow"
  protocol                    = "*"
  source_port_range           = "*"
  destination_port_range      = each.value.port
  source_address_prefix       = "*"
  destination_address_prefix  = each.value.dst
  resource_group_name         = azurerm_resource_group.rg.name
  network_security_group_name = azurerm_network_security_group.cae.name
}

# Bank portals call the federation portal through the environment's own ingress IP (Easy Auth applies there).
resource "azurerm_network_security_rule" "egress_env_ingress" {
  count                       = var.egress_lockdown ? 1 : 0
  name                        = "allow-env-ingress"
  priority                    = 180
  direction                   = "Outbound"
  access                      = "Allow"
  protocol                    = "Tcp"
  source_port_range           = "*"
  destination_port_range      = "443"
  source_address_prefix       = "*"
  destination_address_prefix  = azurerm_container_app_environment.cae.static_ip_address
  resource_group_name         = azurerm_resource_group.rg.name
  network_security_group_name = azurerm_network_security_group.cae.name
}

resource "azurerm_network_security_rule" "deny_internet" {
  count                       = var.egress_lockdown ? 1 : 0
  name                        = "deny-internet"
  priority                    = 4000
  direction                   = "Outbound"
  access                      = "Deny"
  protocol                    = "*"
  source_port_range           = "*"
  destination_port_range      = "*"
  source_address_prefix       = "*"
  destination_address_prefix  = "Internet"
  resource_group_name         = azurerm_resource_group.rg.name
  network_security_group_name = azurerm_network_security_group.cae.name
}

resource "azurerm_subnet_network_security_group_association" "cae" {
  subnet_id                 = azurerm_subnet.cae.id
  network_security_group_id = azurerm_network_security_group.cae.id
}

resource "azurerm_private_dns_zone" "zones" {
  for_each            = toset(local.privatelink_zones)
  name                = each.value
  resource_group_name = azurerm_resource_group.rg.name
  tags                = local.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "links" {
  for_each              = azurerm_private_dns_zone.zones
  name                  = "link-${replace(each.key, ".", "-")}"
  resource_group_name   = azurerm_resource_group.rg.name
  private_dns_zone_name = each.value.name
  virtual_network_id    = azurerm_virtual_network.vnet.id
  tags                  = local.tags
}

# ------------------------------------------------------------------ Container Apps environment

resource "azurerm_container_app_environment" "cae" {
  name                       = "cae-${local.name}"
  location                   = var.location
  resource_group_name        = azurerm_resource_group.rg.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.law.id
  infrastructure_subnet_id   = azurerm_subnet.cae.id
  tags                       = local.tags

  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }

  depends_on = [azurerm_subnet_network_security_group_association.cae]

  lifecycle {
    ignore_changes = [infrastructure_resource_group_name]
  }
}

# ------------------------------------------------------------------ policy as code (HG-RES)

data "azurerm_policy_definition" "allowed_locations" {
  display_name = "Allowed locations"
}

resource "azurerm_resource_group_policy_assignment" "allowed_locations" {
  name                 = "allowed-locations-in-country"
  resource_group_id    = azurerm_resource_group.rg.id
  policy_definition_id = data.azurerm_policy_definition.allowed_locations.id
  description          = "HG-RES: every resource in the approved in-country region"
  parameters           = jsonencode({ listOfAllowedLocations = { value = [var.location, "global"] } })
}

resource "azurerm_policy_definition" "regional_models_only" {
  name         = "deny-non-regional-model-deployments-${local.token}"
  policy_type  = "Custom"
  mode         = "All"
  display_name = local.models_in_country ? "Deny Global / Data Zone model deployments (in-country inference only)" : "Deny Global model deployments (APAC data zone or in-country inference only)"
  policy_rule = jsonencode({
    if = {
      allOf = [
        { field = "type", equals = "Microsoft.CognitiveServices/accounts/deployments" },
        { field = "Microsoft.CognitiveServices/accounts/deployments/sku.name", in = concat(["GlobalStandard", "GlobalProvisionedManaged", "GlobalBatch", "DataZoneProvisionedManaged", "DataZoneBatch", "DeveloperTier"], local.models_in_country ? ["DataZoneStandard"] : []) }
      ]
    }
    then = { effect = "deny" }
  })
}

resource "azurerm_resource_group_policy_assignment" "regional_models_only" {
  name                 = "regional-models-only"
  resource_group_id    = azurerm_resource_group.rg.id
  policy_definition_id = azurerm_policy_definition.regional_models_only.id
  description          = local.models_in_country ? "HG-RES: model inference must stay in the deployment geography" : "Synthetic data only: model inference must stay in the APAC data zone (does not meet HG-RES)"
}

resource "time_sleep" "policy_propagation" {
  depends_on      = [azurerm_resource_group_policy_assignment.regional_models_only, azurerm_resource_group_policy_assignment.allowed_locations]
  create_duration = "30s"
}
