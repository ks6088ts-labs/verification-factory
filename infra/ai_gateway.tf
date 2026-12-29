# Opt-in AI gateway (AI_GATEWAY=apim | apim-private) and Defender for AI (DEFENDER_FOR_AI=on). Both default to off.
#
# The gateway puts Azure API Management (StandardV2) between the workloads and the model endpoint. It adds a single
# entry point with Entra token validation (only the platform's managed identities), per-client token limits and token
# metrics; it does not replace the in-process charter, budgets and runtime policy (ADR-A03, ADR-I07).
#
# Network: outbound VNet integration (delegated subnet) reaches the AI Services private endpoint; inbound traffic uses a
# private endpoint on the Gateway sub-resource. APIM allows public network access to be disabled only after a private
# endpoint exists, so provision once with "apim" and again with "apim-private". Request/response bodies are never logged.
# Not deployed or measured in this repository; validated with terraform validate/tflint only.

locals {
  ai_gateway_enabled = contains(["apim", "apim-private"], var.ai_gateway)
  ai_gateway_count   = local.ai_gateway_enabled ? 1 : 0
  # Workloads call the gateway when it is enabled, the AI Services account otherwise.
  aoai_endpoint = local.ai_gateway_enabled ? "${azurerm_api_management.ai_gw[0].gateway_url}/" : azurerm_cognitive_account.ai.endpoint
  ai_gateway_clients = merge(
    { for k, v in azurerm_user_assigned_identity.bank_app : k => v.client_id },
    { fed = azurerm_user_assigned_identity.fed.client_id, eval = azurerm_user_assigned_identity.eval.client_id },
  )
  ai_gateway_policy = <<-XML
    <policies>
      <inbound>
        <base />
        <validate-azure-ad-token tenant-id="${local.tenant_id}" header-name="Authorization" failed-validation-httpcode="401" failed-validation-error-message="Unauthorized">
          <client-application-ids>
            %{~for id in values(local.ai_gateway_clients)~}
            <application-id>${id}</application-id>
            %{~endfor~}
          </client-application-ids>
          <audiences>
            <audience>https://cognitiveservices.azure.com</audience>
          </audiences>
        </validate-azure-ad-token>
        <llm-token-limit counter-key="@(context.Request.Headers.GetValueOrDefault(&quot;Authorization&quot;,&quot;&quot;).AsJwt()?.Claims.GetValueOrDefault(&quot;appid&quot;, &quot;unknown&quot;))" tokens-per-minute="${var.ai_gateway_tokens_per_minute}" estimate-prompt-tokens="false" remaining-tokens-header-name="x-remaining-tokens" />
        <llm-emit-token-metric namespace="factory-ai-gateway">
          <dimension name="Client" value="@(context.Request.Headers.GetValueOrDefault(&quot;Authorization&quot;,&quot;&quot;).AsJwt()?.Claims.GetValueOrDefault(&quot;appid&quot;, &quot;unknown&quot;))" />
          <dimension name="API ID" />
        </llm-emit-token-metric>
        <authentication-managed-identity resource="https://cognitiveservices.azure.com" />
      </inbound>
      <backend>
        <base />
      </backend>
      <outbound>
        <base />
      </outbound>
      <on-error>
        <base />
      </on-error>
    </policies>
  XML
}

resource "azurerm_subnet" "apim" {
  count                = local.ai_gateway_count
  name                 = "snet-apim"
  resource_group_name  = azurerm_resource_group.rg.name
  virtual_network_name = azurerm_virtual_network.vnet.name
  address_prefixes     = ["10.60.3.0/27"]
  delegation {
    name = "apim-v2-integration"
    service_delegation {
      name    = "Microsoft.Web/serverFarms"
      actions = ["Microsoft.Network/virtualNetworks/subnets/action"]
    }
  }
}

resource "azurerm_api_management" "ai_gw" {
  count                         = local.ai_gateway_count
  name                          = "apim-${local.name}-${local.token}"
  location                      = var.location
  resource_group_name           = azurerm_resource_group.rg.name
  publisher_name                = "Migration factory (synthetic)"
  publisher_email               = "noreply@example.invalid"
  sku_name                      = "StandardV2_1"
  virtual_network_type          = "External" # StandardV2: outbound VNet integration only; inbound uses the private endpoint
  public_network_access_enabled = var.ai_gateway != "apim-private"
  tags                          = local.tags

  identity {
    type = "SystemAssigned"
  }

  virtual_network_configuration {
    subnet_id = azurerm_subnet.apim[0].id
  }
}

resource "azurerm_private_endpoint" "ai_gw" {
  count               = local.ai_gateway_count
  name                = "pe-apim-${local.name}"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  subnet_id           = azurerm_subnet.pe.id
  tags                = local.tags
  private_service_connection {
    name                           = "apim"
    private_connection_resource_id = azurerm_api_management.ai_gw[0].id
    subresource_names              = ["Gateway"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "apim"
    private_dns_zone_ids = [azurerm_private_dns_zone.zones["privatelink.azure-api.net"].id]
  }
}

resource "azurerm_role_assignment" "ai_gw_openai_user" {
  count                = local.ai_gateway_count
  scope                = azurerm_cognitive_account.ai.id
  role_definition_name = "Cognitive Services OpenAI User"
  principal_id         = azurerm_api_management.ai_gw[0].identity[0].principal_id
}

resource "azurerm_role_assignment" "ai_gw_metrics_publisher" {
  count                = local.ai_gateway_count
  scope                = azurerm_application_insights.ai.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = azurerm_api_management.ai_gw[0].identity[0].principal_id
}

resource "azurerm_api_management_api" "aoai" {
  count                 = local.ai_gateway_count
  name                  = "aoai"
  resource_group_name   = azurerm_resource_group.rg.name
  api_management_name   = azurerm_api_management.ai_gw[0].name
  revision              = "1"
  display_name          = "Azure OpenAI (in-country AI Services)"
  path                  = "openai"
  protocols             = ["https"]
  service_url           = "${azurerm_cognitive_account.ai.endpoint}openai"
  subscription_required = false # callers authenticate with Entra tokens validated by policy
}

resource "azurerm_api_management_api_operation" "aoai" {
  for_each            = local.ai_gateway_enabled ? toset(["GET", "POST"]) : toset([])
  operation_id        = "all-${lower(each.key)}"
  api_name            = azurerm_api_management_api.aoai[0].name
  api_management_name = azurerm_api_management.ai_gw[0].name
  resource_group_name = azurerm_resource_group.rg.name
  display_name        = "${each.key} /*"
  method              = each.key
  url_template        = "/*"
}

resource "azurerm_api_management_api_policy" "aoai" {
  count               = local.ai_gateway_count
  api_name            = azurerm_api_management_api.aoai[0].name
  api_management_name = azurerm_api_management.ai_gw[0].name
  resource_group_name = azurerm_resource_group.rg.name
  xml_content         = local.ai_gateway_policy
}

# Application Insights has local authentication disabled, so the logger uses the gateway's managed identity.
resource "azapi_resource" "ai_gw_logger" {
  count     = local.ai_gateway_count
  type      = "Microsoft.ApiManagement/service/loggers@2024-05-01"
  name      = "appinsights"
  parent_id = azurerm_api_management.ai_gw[0].id
  body = {
    properties = {
      loggerType = "applicationInsights"
      resourceId = azurerm_application_insights.ai.id
      credentials = {
        connectionString = azurerm_application_insights.ai.connection_string
        identityClientId = "SystemAssigned"
      }
    }
  }
  depends_on = [azurerm_role_assignment.ai_gw_metrics_publisher]
}

# Custom token metrics need "metrics": true, which azurerm_api_management_diagnostic does not expose. No bodies are logged.
resource "azapi_resource" "ai_gw_diagnostic" {
  count     = local.ai_gateway_count
  type      = "Microsoft.ApiManagement/service/apis/diagnostics@2024-05-01"
  name      = "applicationinsights"
  parent_id = azurerm_api_management_api.aoai[0].id
  body = {
    properties = {
      loggerId    = azapi_resource.ai_gw_logger[0].id
      alwaysLog   = "allErrors"
      metrics     = true
      verbosity   = "information"
      logClientIp = false
      sampling    = { samplingType = "fixed", percentage = 100 }
      frontend    = { request = { body = { bytes = 0 } }, response = { body = { bytes = 0 } } }
      backend     = { request = { body = { bytes = 0 } }, response = { body = { bytes = 0 } } }
    }
  }
}

resource "azurerm_monitor_diagnostic_setting" "ai_gw" {
  count                      = local.ai_gateway_count
  name                       = "diag"
  target_resource_id         = azurerm_api_management.ai_gw[0].id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.law.id
  enabled_log { category_group = "audit" }
  enabled_metric { category = "AllMetrics" }
}

# Defender for AI threat protection is a SUBSCRIPTION-WIDE plan. Enabling it here affects every AI resource in the
# subscription, and destroying this environment resets the plan to Free for the whole subscription (provider behaviour).
# Use it only in a subscription dedicated to this workload, or manage the plan outside this stack.
resource "azurerm_security_center_subscription_pricing" "ai" {
  count         = var.defender_for_ai == "on" ? 1 : 0
  tier          = "Standard"
  resource_type = "AI"
}
