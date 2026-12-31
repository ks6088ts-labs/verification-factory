# Plan-only checks with mocked providers (no credentials, no cloud calls): every opt-in agent-platform feature is
# absent by default, and all of them together still plan. Run: terraform -chdir=infra test
mock_provider "azurerm" {
  mock_data "azurerm_policy_definition" {
    defaults = { id = "/providers/Microsoft.Authorization/policyDefinitions/e56962a6-4747-49cd-b67b-bf8b01975c4c" }
  }
  mock_data "azurerm_client_config" {
    defaults = { tenant_id = "00000000-0000-0000-0000-0000000000aa", object_id = "00000000-0000-0000-0000-0000000000ab", subscription_id = "00000000-0000-0000-0000-0000000000ac" }
  }
  mock_data "azurerm_subscription" {
    defaults = { subscription_id = "00000000-0000-0000-0000-0000000000ac", id = "/subscriptions/00000000-0000-0000-0000-0000000000ac" }
  }
}
mock_provider "azapi" {}
mock_provider "azuread" {
  mock_data "azuread_client_config" {
    defaults = { object_id = "00000000-0000-0000-0000-0000000000ad", tenant_id = "00000000-0000-0000-0000-0000000000aa" }
  }
  mock_data "azuread_user" {
    defaults = { object_id = "00000000-0000-0000-0000-0000000000ae", mail = "" }
  }
}
mock_provider "random" {}
mock_provider "time" {}

variables {
  environment_name             = "t1"
  location                     = "japaneast"
  principal_id                 = "00000000-0000-0000-0000-000000000001"
  kit_publisher_kid            = "kid"
  kit_publisher_public_key_b64 = "eA=="
}

run "default_off" {
  command = plan
  assert {
    condition     = length(azurerm_cognitive_account_project.bank) == 0 && length(azapi_resource.sandbox_group) == 0 && length(azurerm_cognitive_account_rai_policy.prompt_shields) == 0
    error_message = "opt-in resources must be absent by default"
  }
  assert {
    condition     = length(azurerm_user_assigned_identity.bank_worker) == 0 && length(azuread_group.bank_sql) == 0
    error_message = "worker identity split must be off by default"
  }
  assert {
    condition     = toset(keys(local.ai_users)) == toset(["bank-a", "bank-b", "deployer", "fed", "eval"]) && toset(keys(local.all_identities)) == toset(["bank-a-app", "bank-b-app", "bank-a-oracle", "bank-b-oracle", "fed", "eval"])
    error_message = "default role assignment keys must preserve their existing addresses"
  }
  assert {
    condition     = length(local.agent_platform_env["bank-a"]) == 0
    error_message = "no agent-platform env by default"
  }
  assert {
    condition     = !contains(keys(local.common_env), "FACTORY_DEMO_SINGLE_USER")
    error_message = "the demo single-user waiver must be off by default"
  }
  assert {
    condition     = length(local.default_tags) > 0 && alltrue([for k, v in local.default_tags : azurerm_resource_group.rg.tags[k] == v && azurerm_container_app_environment.cae.tags[k] == v])
    error_message = "default_tags.json must be applied to every resource through local.tags"
  }
}

run "data_zone_models_are_allowed_for_synthetic_data_by_default" {
  command = plan
  variables {
    models = {
      "gpt-4.1-mini" = { version = "2025-04-14", capacity = 1 }
      "new-model"    = { version = "1", capacity = 1, sku = "DataZoneStandard" }
    }
  }
  assert {
    condition     = azurerm_cognitive_deployment.models["new-model"].sku[0].name == "DataZoneStandard" && local.common_env["FACTORY_DEFAULT_MODEL"] == ""
    error_message = "the newer models are deployed and the harness profile chooses the default"
  }
  assert {
    condition     = local.deployment_profile.model_processing_scope == "apac-datazone" && local.deployment_profile.data_classification == "synthetic-only"
    error_message = "the workers must know that inference may leave the country, and that all data is synthetic"
  }
  assert {
    condition     = !strcontains(azurerm_policy_definition.regional_models_only.policy_rule, "\"DataZoneStandard\"") && strcontains(azurerm_policy_definition.regional_models_only.policy_rule, "\"GlobalStandard\"")
    error_message = "Global deployments stay denied"
  }
}

run "in_country_keeps_regional_standard_only" {
  command = plan
  variables {
    model_processing = "in-country"
    candidate_models = { "new-model" = { version = "1", capacity = 1, sku = "DataZoneStandard" } }
  }
  assert {
    condition     = alltrue([for d in azurerm_cognitive_deployment.models : d.sku[0].name == "Standard"]) && !contains(split(",", local.common_env["AOAI_DEPLOYMENTS"]), "new-model")
    error_message = "in-country mode must not deploy or offer a data zone model"
  }
  assert {
    condition     = contains(keys(local.models), local.common_env["FACTORY_DEFAULT_MODEL"])
    error_message = "the in-country default model must be deployed"
  }
  assert {
    condition     = local.deployment_profile.model_deployment_types == tolist(["Standard"]) && strcontains(azurerm_policy_definition.regional_models_only.policy_rule, "\"DataZoneStandard\"")
    error_message = "in-country mode must deny data zone deployments"
  }
}

run "service_alerts_notify_operations_and_silence_is_an_alert" {
  command = plan
  assert {
    condition     = toset(keys(azurerm_monitor_scheduled_query_rules_alert_v2.service)) == toset(["api-slow", "api-errors", "monitor-silent", "work-stopped"])
    error_message = "every service level needs its alert"
  }
  assert {
    condition     = azurerm_monitor_scheduled_query_rules_alert_v2.service["monitor-silent"].criteria[0].operator == "LessThan" && azurerm_monitor_scheduled_query_rules_alert_v2.service["monitor-silent"].severity == 1
    error_message = "missing monitor telemetry must raise the most severe alert"
  }
}

run "only_alerts_on_tables_created_at_first_ingestion_skip_query_validation" {
  command = plan
  assert {
    condition     = alltrue([for a in azurerm_monitor_scheduled_query_rules_alert_v2.service : a.skip_query_validation == strcontains(a.criteria[0].query, "_CL")])
    error_message = "a new workspace has no _CL table yet, so Azure rejects a validated query on it; every other query must stay validated"
  }
}

run "distinct_humans_required_by_default" {
  command = plan
  variables {
    requester_upn = "solo@example.test"
    approver_upn  = "SOLO@example.test"
  }
  expect_failures = [var.demo_single_user]
}

run "legacy_expert_differs_from_requester_by_default" {
  command = plan
  variables {
    requester_upn     = "solo@example.test"
    legacy_expert_upn = "SOLO@example.test"
  }
  expect_failures = [var.demo_single_user]
}

run "legacy_expert_gets_every_bank_role" {
  command = plan
  variables {
    requester_upn     = "alice@example.test"
    legacy_expert_upn = "expert@example.test"
  }
  assert {
    condition     = toset([for k, a in local.human_assignments : a.role if startswith(k, "legacy_expert:")]) == toset(["Bank.bank-a.LegacyExpert", "Bank.bank-b.LegacyExpert"])
    error_message = "the legacy expert reviews catalogues in every bank and holds no other role"
  }
}

run "demo_single_user" {
  command = plan
  variables {
    demo_single_user  = "on"
    requester_upn     = "solo@example.test"
    approver_upn      = "solo@example.test"
    cab_member_upn    = "solo@example.test"
    legacy_expert_upn = "solo@example.test"
  }
  assert {
    condition     = length(local.human_assignments) == 12 && length(distinct([for a in values(local.human_assignments) : a.role])) == 12
    error_message = "one person gets every human role exactly once (5 requester + 5 approver-only + 2 legacy expert roles)"
  }
  assert {
    condition     = local.common_env["FACTORY_DEMO_SINGLE_USER"] == "true"
    error_message = "the apps must know the waiver is on"
  }
}

run "all_on" {
  command = plan
  variables {
    agent_host              = "foundry-hosted"
    drill_host              = "aca-sandbox"
    worker_identity         = "split"
    model_guardrails        = "prompt-shields"
    sandbox_disk_image      = "img-1"
    hosted_agent_principals = "bank-a:a2:11111111-1111-1111-1111-111111111111:22222222-2222-2222-2222-222222222222;bank-a:a1:33333333-3333-3333-3333-333333333333:44444444-4444-4444-4444-444444444444"
  }
  assert {
    condition     = length(azurerm_cognitive_account_project.bank) == 2 && length(azapi_resource.sandbox_group) == 2 && length(azurerm_cognitive_account_rai_policy.prompt_shields) == 1
    error_message = "opt-in resources expected"
  }
  assert {
    condition     = length(azurerm_user_assigned_identity.bank_worker) == 2 && length(azuread_group.bank_sql) == 2
    error_message = "split identities expected"
  }
  assert {
    condition     = toset(keys(local.ai_users)) == toset(["bank-a", "bank-b", "bank-a-worker", "bank-b-worker", "deployer", "fed", "eval"]) && toset(keys(local.all_identities)) == toset(["bank-a-app", "bank-b-app", "bank-a-worker", "bank-b-worker", "bank-a-oracle", "bank-b-oracle", "fed", "eval"])
    error_message = "split role assignment keys must preserve their existing addresses"
  }
  assert {
    condition     = length(local.hosted_agent_callers["bank-a"]) == 1 && length(local.hosted_agent_callers["bank-b"]) == 0 && length(azurerm_role_assignment.hosted_agent_models) == 2
    error_message = "only the bank's hosted A2 may call its oracle; every hosted agent gets model access"
  }
  assert {
    condition     = local.agent_platform_env["bank-a"]["AGENT_HOST"] == "foundry-hosted" && local.agent_platform_env["bank-a"]["DRILL_HOST"] == "aca-sandbox"
    error_message = "agent-platform env expected"
  }
}
