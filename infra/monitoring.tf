locals {
  alert_email = var.requester_upn == "" ? "" : try(data.azuread_user.requester[0].mail, "") != "" ? data.azuread_user.requester[0].mail : var.requester_upn
}

resource "azurerm_monitor_action_group" "ops" {
  name                = "ag-${local.name}-ops"
  resource_group_name = azurerm_resource_group.rg.name
  short_name          = "factoryops"
  tags                = local.tags
  dynamic "email_receiver" {
    for_each = local.alert_email == "" ? [] : [local.alert_email]
    content {
      name                    = "requester"
      email_address           = email_receiver.value
      use_common_alert_schema = true
    }
  }
}

# Cutover monitor raised Hold/Unknown (the monitor itself is the source of truth; this is notification only).
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "cutover_hold" {
  name                 = "alert-${local.name}-cutover-hold"
  resource_group_name  = azurerm_resource_group.rg.name
  location             = var.location
  scopes               = [azurerm_log_analytics_workspace.law.id]
  severity             = 1
  evaluation_frequency = "PT1M"
  window_duration      = "PT5M"
  description          = "Deterministic cutover rule fired (Hold) or monitoring became Unknown. Humans decide in the federation portal."
  criteria {
    query                   = <<-KQL
      AppTraces
      | where Properties.event == "monitor.alert"
      | summarize n = count() by rule = tostring(Properties.rule_id), severity = tostring(Properties.severity), target = tostring(Properties.target)
    KQL
    time_aggregation_method = "Count"
    operator                = "GreaterThan"
    threshold               = 0
  }
  action {
    action_groups = [azurerm_monitor_action_group.ops.id]
  }
  tags = local.tags
}

resource "azurerm_monitor_scheduled_query_rules_alert_v2" "security_denied" {
  name                 = "alert-${local.name}-security-denied"
  resource_group_name  = azurerm_resource_group.rg.name
  location             = var.location
  scopes               = [azurerm_log_analytics_workspace.law.id]
  severity             = 2
  evaluation_frequency = "PT5M"
  window_duration      = "PT15M"
  description          = "Denied operations (scope, role, agent approval, export gate, tool, opt-in runtime policy deny/escalate) above baseline."
  criteria {
    query                   = <<-KQL
      AppTraces
      | where Properties.event == "security.denied"
          or (Properties.event == "policy.decision" and tostring(Properties.outcome) in ("deny", "escalate"))
      | extend action = iff(Properties.event == "policy.decision", strcat("policy.", tostring(Properties.hook)), tostring(Properties.action))
      | extend reason = iff(Properties.event == "policy.decision", tostring(Properties.rule_id), tostring(Properties.reason))
      | summarize n = count() by action, reason
    KQL
    time_aggregation_method = "Count"
    operator                = "GreaterThan"
    threshold               = 5
  }
  action {
    action_groups = [azurerm_monitor_action_group.ops.id]
  }
  tags = local.tags
}

# Service-level alerts of the factory itself. Objectives, owners and runbooks: docs/operations.md.
# Every query returns one row with n, so that "no telemetry at all" is evaluated instead of being silently skipped.
locals {
  service_alerts = {
    "api-slow" = {
      severity    = 2
      frequency   = "PT5M"
      window      = "PT15M"
      operator    = "GreaterThan"
      threshold   = 0
      description = "SLO-1: a portal's read API exceeded p95 1 s with at least 20 requests in 15 minutes."
      query       = <<-KQL
        AppRequests
        | where AppRoleName in ("bank-portal", "fed-portal") and Name startswith "GET /api/"
        | summarize requests = count(), p95 = percentile(DurationMs, 95) by AppRoleName
        | summarize n = countif(requests >= 20 and p95 > 1000)
      KQL
    }
    "api-errors" = {
      severity    = 2
      frequency   = "PT5M"
      window      = "PT15M"
      operator    = "GreaterThan"
      threshold   = 4
      description = "SLO-2: five or more HTTP 5xx answers in 15 minutes, including those that the sign-in sidecar gives before the app is reached."
      # ContainerAppConsoleLogs_CL exists only after the first console log arrives, which is after this rule is created.
      skip_query_validation = true
      query                 = <<-KQL
        let app = AppRequests
            | where AppRoleName in ("bank-portal", "fed-portal", "oracle") and toint(ResultCode) >= 500
            | project TimeGenerated;
        let sidecar = ContainerAppConsoleLogs_CL
            | where ContainerName_s == "http-auth" and Log_s startswith "fail: Middleware" and Log_s has "Failed to forward request"
            | project TimeGenerated;
        union app, sidecar
        | summarize n = count()
      KQL
    }
    "monitor-silent" = {
      severity    = 1
      frequency   = "PT1M"
      window      = "PT5M"
      operator    = "LessThan"
      threshold   = 1
      description = "SLO-3: the deterministic monitor has not reported ready for 5 minutes. Silence is Unknown, never normal."
      query       = <<-KQL
        AppRequests
        | where AppRoleName == "fed-monitor" and Name == "GET /readyz" and toint(ResultCode) == 200
        | summarize n = count()
      KQL
    }
    "work-stopped" = {
      severity    = 2
      frequency   = "PT5M"
      window      = "PT15M"
      operator    = "GreaterThan"
      threshold   = 0
      description = "SLO-4: a run failed or was dead-lettered, or an agent stopped (budget, model or tool failure). The run stays Incomplete."
      query       = <<-KQL
        AppTraces
        | where Properties.event in ("agent.stopped", "agent.runtime_failed", "worker.message_dead_lettered")
            or (Properties.event == "run.state_changed" and Properties.status == "Failed")
        | summarize n = count()
      KQL
    }
  }
}

resource "azurerm_monitor_scheduled_query_rules_alert_v2" "service" {
  for_each              = local.service_alerts
  name                  = "alert-${local.name}-${each.key}"
  resource_group_name   = azurerm_resource_group.rg.name
  location              = var.location
  scopes                = [azurerm_log_analytics_workspace.law.id]
  severity              = each.value.severity
  evaluation_frequency  = each.value.frequency
  window_duration       = each.value.window
  description           = each.value.description
  skip_query_validation = try(each.value.skip_query_validation, false)
  criteria {
    query                   = each.value.query
    time_aggregation_method = "Total"
    metric_measure_column   = "n"
    operator                = each.value.operator
    threshold               = each.value.threshold
  }
  action {
    action_groups = [azurerm_monitor_action_group.ops.id]
  }
  tags = local.tags
}

resource "random_uuid" "workbook" {}

resource "azurerm_application_insights_workbook" "ops" {
  name                = random_uuid.workbook.result
  resource_group_name = azurerm_resource_group.rg.name
  location            = var.location
  display_name        = "Migration factory operations (${var.environment_name})"
  source_id           = lower(azurerm_application_insights.ai.id)
  data_json           = templatefile("${path.module}/workbooks/operations.json", { law_id = lower(azurerm_log_analytics_workspace.law.id) })
  tags                = local.tags
}

resource "azurerm_consumption_budget_resource_group" "budget" {
  name              = "budget-${local.name}"
  resource_group_id = azurerm_resource_group.rg.id
  amount            = var.budget_amount
  time_grain        = "Monthly"
  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", time_static.created.rfc3339)
  }
  notification {
    enabled        = true
    threshold      = 80
    operator       = "GreaterThan"
    contact_groups = [azurerm_monitor_action_group.ops.id]
  }
  notification {
    enabled        = true
    threshold      = 100
    operator       = "GreaterThan"
    threshold_type = "Forecasted"
    contact_groups = [azurerm_monitor_action_group.ops.id]
  }
  lifecycle {
    ignore_changes = [time_period]
  }
}
