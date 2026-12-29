# Opt-in agent execution platforms and model guardrails. Every block here is off by default and only tightens or adds
# isolation; the deterministic oracle, permits and human decisions are unchanged. Validated with terraform
# validate/tflint only: nothing in this file has been deployed or measured in this repository.
#
# - AGENT_HOST=foundry-hosted (ADR-I08): one Foundry project per bank on the in-country AI Services account. A1, A2 and
#   A5 run there as hosted agents (VM-isolated session sandboxes, one Entra agent identity each). Agent versions are
#   deployed with `azd ai agent` from infra/hosted-agents (the Terraform azurerm provider has no hosted-agent resource).
# - DRILL_HOST=aca-sandbox (ADR-I09): one Azure Container Apps sandbox group per bank (preview), linked to this
#   environment. Only that bank's worker may create sandboxes in it; sandboxes get no identity and deny-all egress.
# - MODEL_GUARDRAILS=prompt-shields: a blocking content-filter policy on every model deployment.

locals {
  foundry_hosted = var.agent_host == "foundry-hosted"
  aca_sandboxes  = var.drill_host == "aca-sandbox"
  guardrails     = var.model_guardrails == "prompt-shields"

  foundry_project_endpoints = { for b in keys(var.banks) : b => "https://${azurerm_cognitive_account.ai.custom_subdomain_name}.services.ai.azure.com/api/projects/proj-${b}" }

  agent_platform_env = {
    for b in keys(var.banks) : b => merge(
      local.foundry_hosted ? { AGENT_HOST = "foundry-hosted", FOUNDRY_PROJECT_ENDPOINT = local.foundry_project_endpoints[b] } : {},
      local.aca_sandboxes ? { DRILL_HOST = "aca-sandbox", SANDBOX_GROUP_ID = azapi_resource.sandbox_group[b].id, SANDBOX_DISK_IMAGE = var.sandbox_disk_image } : {},
    )
  }
}

# ------------------------------------------------------------------ Foundry hosted agents (A1, A2, A5)

# Hosted-agent egress is injected into this VNet (instead of the Microsoft-managed network) and inherits the same
# deny-Internet NSG as the Container Apps environment, so model calls and the oracle use private endpoints only.
resource "azurerm_subnet" "agents" {
  count                = local.foundry_hosted ? 1 : 0
  name                 = "snet-agents"
  resource_group_name  = azurerm_resource_group.rg.name
  virtual_network_name = azurerm_virtual_network.vnet.name
  address_prefixes     = ["10.60.4.0/24"]
  delegation {
    name = "agents"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_subnet_network_security_group_association" "agents" {
  count                     = local.foundry_hosted ? 1 : 0
  subnet_id                 = azurerm_subnet.agents[0].id
  network_security_group_id = azurerm_network_security_group.cae.id
}

resource "azurerm_cognitive_account_project" "bank" {
  for_each             = local.foundry_hosted ? var.banks : {}
  name                 = "proj-${each.key}"
  cognitive_account_id = azurerm_cognitive_account.ai.id
  location             = var.location
  display_name         = "${each.value.display_name} agents"
  description          = "Hosted A1/A2/A5 for ${each.value.display_name} (synthetic data only)"
  tags                 = merge(local.tags, { bank = each.value.display_name })

  identity {
    type = "SystemAssigned"
  }
}

# A bank's worker may invoke only its own bank's hosted agents (never another bank's project).
resource "azurerm_role_assignment" "worker_invokes_hosted" {
  for_each             = local.foundry_hosted ? var.banks : {}
  scope                = azurerm_cognitive_account_project.bank[each.key].id
  role_definition_name = "Azure AI User"
  principal_id         = local.worker_identity[each.key].principal_id
}

# Hosted agents call the in-country model deployments with their own agent identity (no keys).
resource "azurerm_role_assignment" "hosted_agent_models" {
  for_each             = { for a in local.hosted_agents : "${a.bank}-${a.agent}" => a.principal_id }
  scope                = azurerm_cognitive_account.ai.id
  role_definition_name = "Cognitive Services OpenAI User"
  principal_id         = each.value
}

# The deployer publishes agent versions (azd ai agent deploy); it gets no data-plane access to bank stores.
resource "azurerm_role_assignment" "deployer_hosted" {
  for_each             = local.foundry_hosted ? var.banks : {}
  scope                = azurerm_cognitive_account_project.bank[each.key].id
  role_definition_name = "Azure AI User"
  principal_id         = var.principal_id
}

# The project's platform identity pulls the agent image; the registry holds code images only, never data.
resource "azurerm_role_assignment" "project_acr_pull" {
  for_each             = local.foundry_hosted ? var.banks : {}
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_cognitive_account_project.bank[each.key].identity[0].principal_id
}

# ------------------------------------------------------------------ ACA sandboxes for drills and converter batches

resource "azapi_resource" "sandbox_group" {
  for_each  = local.aca_sandboxes ? var.banks : {}
  type      = "Microsoft.App/sandboxGroups@2026-07-01"
  name      = substr("sbx-${each.key}-${local.token}", 0, 32)
  parent_id = azurerm_resource_group.rg.id
  location  = var.location
  tags      = merge(local.tags, { bank = each.value.display_name })
  # Preview resource type that may be newer than the provider's embedded schema.
  schema_validation_enabled = false
  body = {
    properties = {
      environmentId = azurerm_container_app_environment.cae.id
    }
  }
}

resource "azurerm_role_assignment" "worker_sandbox_owner" {
  for_each             = local.aca_sandboxes ? var.banks : {}
  scope                = azapi_resource.sandbox_group[each.key].id
  role_definition_name = "Container Apps SandboxGroup Data Owner"
  principal_id         = local.worker_identity[each.key].principal_id
}

# ------------------------------------------------------------------ Prompt Shields on every model deployment

resource "azurerm_cognitive_account_rai_policy" "prompt_shields" {
  count                = local.guardrails ? 1 : 0
  name                 = "factory-prompt-shields"
  cognitive_account_id = azurerm_cognitive_account.ai.id
  base_policy_name     = "Microsoft.DefaultV2"
  mode                 = "Blocking"
  tags                 = local.tags

  dynamic "content_filter" {
    for_each = { for p in setproduct(["Hate", "Sexual", "Violence", "SelfHarm"], ["Prompt", "Completion"]) : "${p[0]}-${p[1]}" => p }
    content {
      name               = content_filter.value[0]
      source             = content_filter.value[1]
      filter_enabled     = true
      block_enabled      = true
      severity_threshold = "Medium"
    }
  }
  content_filter {
    name               = "Jailbreak"
    source             = "Prompt"
    filter_enabled     = true
    block_enabled      = true
    severity_threshold = "High"
  }
  content_filter {
    name               = "Indirect Attack"
    source             = "Prompt"
    filter_enabled     = true
    block_enabled      = true
    severity_threshold = "High"
  }
}
