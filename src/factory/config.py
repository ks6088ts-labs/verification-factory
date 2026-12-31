"""Runtime configuration. Every value comes from the environment (set by Terraform in Azure, defaults locally)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]

Role = Literal["bank-portal", "bank-worker", "oracle", "fed-portal", "fed-monitor", "eval", "local"]


class Settings(BaseSettings):
    # azd exports every environment value to hooks, and opt-in settings use "" for off (AGENT_HOST="", DRILL_HOST=""),
    # so an empty variable means unset and keeps the default.
    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=False, env_ignore_empty=True)

    factory_env: Literal["local", "azure"] = "local"
    factory_role: Role = "local"
    factory_country: str = "JP"
    factory_region: str = "japaneast"

    bank_id: str = "bank-a"
    participant_id: str = ""

    data_dir: Path = PROJECT_ROOT / ".local"
    kit_dir: Path = PROJECT_ROOT / "kit"
    golden_dir: Path = PROJECT_ROOT / "golden"
    banks_dir: Path = PROJECT_ROOT / "banks"
    synthetic_dir: Path = PROJECT_ROOT / "synthetic"
    factory_harness_dir: Path | None = None
    factory_copilot_cli: Path | None = None
    factory_api_url: str | None = None
    factory_api_scope: str | None = None
    factory_mcp_dev_user: str | None = None

    # Azure resources
    azure_client_id: str | None = None
    azure_tenant_id: str | None = None
    sql_server_fqdn: str | None = None
    sql_database: str | None = None
    database_url: str | None = None
    database_url_template: str | None = None  # e.g. mssql+pyodbc://.../{scope}?driver=... (one database per scope)
    storage_account_name: str | None = None
    storage_queue_name: str = "runs"
    keyvault_url: str | None = None
    evidence_key_id: str | None = None
    receipt_key_id: str | None = None
    worker_job_resource_id: str | None = None

    oracle_url: str | None = None
    fed_url: str | None = None
    auth_client_id: str | None = None
    auth_audience: str | None = None

    aoai_endpoint: str | None = None
    aoai_deployments: str = "gpt-6.3-astra,gpt-4.1-mini,gpt-4o"
    factory_default_model: str | None = None  # replaces the harness profile's models (MODEL_PROCESSING=in-country)

    applicationinsights_connection_string: str | None = None

    kit_trust_json: str | None = None
    evidence_trust_json: str | None = None
    receipt_trust_json: str | None = None
    deployment_profile_json: str | None = None
    participants_json: str | None = None
    agent_principal_ids: str = ""

    oracle_urls_json: str | None = None
    portal_urls_json: str | None = None
    ops_storage_account_name: str | None = None
    ops_container: str = "eval-results"

    factory_dev_auth: bool = False
    # Demo-only waiver (azd env DEMO_SINGLE_USER=on): one human may hold every human role, so the human-to-human
    # segregation-of-duties checks are recorded as waived (Reason.SOD_WAIVED_DEMO) instead of refused, and new wave
    # snapshots need one CAB approval. Agents still never approve. The evaluation harness always runs without it.
    factory_demo_single_user: bool = False
    fault_inject: str | None = None  # e.g. "after_commit:a2_testing" for NFR-08 stop injection

    # Opt-in runtime policy as code (ADR-I07): "default" = bundled policy, a path = custom policy, empty = off.
    factory_runtime_policy: str | None = None

    # Opt-in agent host (ADR-I08). "inprocess" runs A1/A2/A5 inside the bank worker; "foundry-hosted" invokes the
    # bank's Foundry hosted agents (own Entra agent identity each) and re-verifies their output in the worker.
    agent_host: Literal["inprocess", "foundry-hosted"] = "inprocess"
    foundry_project_endpoint: str | None = None
    foundry_agent_api_version: str = "v1"
    hosted_agent_timeout_s: float = 900.0
    hosted_agent_role: str | None = None  # the role a hosted-agent container serves (set per agent version)

    # Opt-in drill / SUT execution boundary (ADR-I09). "local" = in-process twin; "aca-sandbox" = one network-isolated
    # Azure Container Apps sandbox per drill (preview service).
    drill_host: Literal["local", "aca-sandbox"] = "local"
    sandbox_group_id: str | None = None  # ARM id of this bank's Microsoft.App/sandboxGroups resource
    sandbox_group_endpoint: str | None = None  # data-plane endpoint; default https://management.<region>.azuredevcompute.io
    sandbox_disk_image: str | None = None  # pinned disk image (app image digest) the sandbox boots from
    sandbox_tier: str = "S"
    sandbox_api_version: str = "2026-07-01"

    # Trusted proxies for X-Forwarded-* (uvicorn). Container Apps ingress runs inside the environment's subnet.
    forwarded_allow_ips: str = "127.0.0.1,10.60.0.0/23"

    heartbeat_interval_s: float = 5.0
    freshness_limit_s: float = 15.0

    @property
    def is_azure(self) -> bool:
        return self.factory_env == "azure"

    def json_value(self, name: str) -> Any:
        raw = getattr(self, name)
        return json.loads(raw) if raw else None

    @property
    def agent_principals(self) -> set[str]:
        return {p.strip().lower() for p in self.agent_principal_ids.split(",") if p.strip()}

    @property
    def model_deployments(self) -> list[str]:
        return [d.strip() for d in self.aoai_deployments.split(",") if d.strip()]

    def bank_data_dir(self, bank_id: str | None = None) -> Path:
        return self.data_dir / (bank_id or self.bank_id)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
