"""Every taggable Azure resource in infra/ carries the shared tags, which include infra/default_tags.json."""

from __future__ import annotations

import json
import re
from pathlib import Path

INFRA = Path(__file__).resolve().parents[1] / "infra"
RESOURCE = re.compile(r'^resource "([^"]+)" "([^"]+)" \{\n(.*?)^\}', re.M | re.S)
TAGS = re.compile(r"^\s*tags\s*=\s*(.+)$", re.M)

# Types without an ARM `tags` property (provider schema), Entra ID objects, and Key Vault keys (whose PUT does not update
# an existing key, so tags would show as drift on every plan). Add a type here only if it cannot take the default tags.
UNTAGGED = {
    "azapi:Microsoft.ApiManagement/service/apis/diagnostics",
    "azapi:Microsoft.ApiManagement/service/loggers",
    "azapi:Microsoft.App/containerApps/authConfigs",
    "azapi:Microsoft.KeyVault/vaults/keys",
    "azuread_app_role_assignment",
    "azuread_application",
    "azuread_application_identifier_uri",
    "azuread_application_password",
    "azuread_application_pre_authorized",
    "azuread_application_redirect_uris",
    "azuread_group",
    "azuread_service_principal",
    "azurerm_api_management_api",
    "azurerm_api_management_api_operation",
    "azurerm_api_management_api_policy",
    "azurerm_cognitive_deployment",
    "azurerm_consumption_budget_resource_group",
    "azurerm_federated_identity_credential",
    "azurerm_monitor_diagnostic_setting",
    "azurerm_network_security_rule",
    "azurerm_policy_definition",
    "azurerm_resource_group_policy_assignment",
    "azurerm_role_assignment",
    "azurerm_security_center_subscription_pricing",
    "azurerm_storage_container",
    "azurerm_storage_queue",
    "azurerm_subnet",
    "azurerm_subnet_network_security_group_association",
    "random_uuid",
    "time_sleep",
}


def resources() -> list[tuple[str, str, str | None]]:
    found = []
    for path in sorted(INFRA.glob("**/*.tf")):
        if ".terraform" in path.parts:
            continue
        for kind, name, body in RESOURCE.findall(path.read_text()):
            if kind == "azapi_resource":
                type_match = re.search(r'type\s*=\s*"([^"@]+)', body)
                assert type_match, f"{path.name}: azapi_resource.{name} has no literal type"
                kind = f"azapi:{type_match.group(1)}"
            tags = TAGS.search(body)
            found.append((f"{path.relative_to(INFRA)}:{kind}.{name}", kind, tags.group(1) if tags else None))
    return found


def test_default_tags_are_the_base_of_local_tags():
    defaults = json.loads((INFRA / "default_tags.json").read_text())
    assert defaults and all(isinstance(k, str) and isinstance(v, str) for k, v in defaults.items())
    main = (INFRA / "main.tf").read_text()
    assert 'default_tags = jsondecode(file("${path.module}/default_tags.json"))' in main
    assert "tags = merge(local.default_tags, {" in main


def test_every_taggable_resource_uses_shared_tags():
    found = resources()
    assert found
    missing = [where for where, kind, tags in found if tags is None and kind not in UNTAGGED]
    assert not missing, f"add `tags = local.tags` (or a merge of it): {missing}"
    custom = [where for where, _, tags in found if tags is not None and "local.tags" not in tags]
    assert not custom, f"tags must start from local.tags so the default tags apply: {custom}"


def test_bank_stamp_tags_derive_from_root_tags():
    federation = (INFRA / "federation.tf").read_text()
    stamp = (INFRA / "modules/bank_stamp/main.tf").read_text()
    assert re.search(r"^\s*tags\s*=\s*local\.tags\s*$", federation.split('module "bank"', 1)[1].split("\n}", 1)[0], re.M)
    assert re.search(r"^\s*tags\s*=\s*merge\(var\.tags,", stamp, re.M)
