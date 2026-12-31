"""Environment wiring: picks Azure (managed identity) or local implementations for each port."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from factory.config import Settings, get_settings
from factory.contracts import BankProfile, CountryDeploymentProfile
from factory.db import BankBase, Database, FedBase, database_url
from factory.signing import KeyVaultSigner, LocalSigner, Signer, TrustedKey, TrustRegistry
from factory.storage import ArtifactStore, AzureBlobArtifactStore, LocalArtifactStore


@lru_cache
def credential() -> Any:
    from azure.identity import DefaultAzureCredential, ManagedIdentityCredential

    s = get_settings()
    if s.is_azure and s.azure_client_id:
        return ManagedIdentityCredential(client_id=s.azure_client_id)
    return DefaultAzureCredential(exclude_interactive_browser_credential=True)


@lru_cache
def bank_db(bank_id: str | None = None) -> Database:
    s = get_settings()
    db = Database(database_url(s, bank_id or s.bank_id), BankBase)
    db.create_all()
    return db


@lru_cache
def fed_db() -> Database:
    db = Database(database_url(get_settings(), "federation"), FedBase)
    db.create_all()
    return db


@lru_cache
def artifact_store(bank_id: str | None = None) -> ArtifactStore:
    s = get_settings()
    if s.is_azure and s.storage_account_name:
        return AzureBlobArtifactStore(s.storage_account_name, credential())
    return LocalArtifactStore(s.bank_data_dir(bank_id) / "blob")


def _local_signer(name: str) -> LocalSigner:
    s = get_settings()
    return LocalSigner(s.data_dir / "keys" / f"{name}.pem")


@lru_cache
def evidence_signer(bank_id: str | None = None) -> Signer:
    s = get_settings()
    if s.is_azure and s.evidence_key_id:
        return KeyVaultSigner(s.evidence_key_id, credential())
    return _local_signer(f"{bank_id or s.bank_id}-evidence-signing")


@lru_cache
def receipt_signer(bank_id: str | None = None) -> Signer:
    s = get_settings()
    if s.is_azure and s.receipt_key_id:
        return KeyVaultSigner(s.receipt_key_id, credential())
    return _local_signer(f"{bank_id or s.bank_id}-receipt-signing")


def kit_publisher_signer() -> LocalSigner:
    return _local_signer("kit-publisher-dev")


def evidence_trust(bank_id: str | None = None) -> TrustRegistry:
    """In-bank trust point for evidence packages (configured independently of the package)."""
    s = get_settings()
    entries = s.json_value("evidence_trust_json")
    if entries:
        return TrustRegistry([TrustedKey(e["kid"], e.get("public_key_pem", ""), e.get("issuer", "")) for e in entries])
    signer = _local_signer(f"{bank_id or s.bank_id}-evidence-signing")
    return TrustRegistry([TrustedKey(signer.kid, signer.public_key_pem(), f"{bank_id or s.bank_id}/evidence-signing")])


def receipt_trust() -> tuple[TrustRegistry, dict[str, str]]:
    """Federation trust registry for receipts and the kid -> participant binding."""
    s = get_settings()
    entries = s.json_value("receipt_trust_json")
    if not entries:
        entries = []
        for p in participants():
            signer = _local_signer(f"{p['bank_scope']}-receipt-signing")
            entries.append({"participant_id": p["participant_id"], "kid": signer.kid, "public_key_pem": signer.public_key_pem()})
    reg = TrustRegistry([TrustedKey(e["kid"], e.get("public_key_pem", ""), e["participant_id"]) for e in entries])
    return reg, {e["kid"]: e["participant_id"] for e in entries}


def kit_trust() -> dict[str, Any]:
    s = get_settings()
    data = s.json_value("kit_trust_json")
    if data:
        return dict(data)
    signer = kit_publisher_signer()
    return {
        "publishers": [
            {
                "publisher_id": "dev-local-publisher",
                "kid": signer.kid,
                "public_key_pem": signer.public_key_pem(),
                "allowed_builders": ["local-dev"],
            }
        ],
        "allowed_kit_versions": ["1.*"],
    }


def participants() -> list[dict[str, str]]:
    s = get_settings()
    data = s.json_value("participants_json")
    if data:
        return list(data)
    return [
        {"participant_id": "P-7F3A", "bank_scope": "bank-a", "display_name": "Bank-A"},
        {"participant_id": "P-2C91", "bank_scope": "bank-b", "display_name": "Bank-B"},
    ]


def participant_for_bank(bank_id: str) -> str:
    for p in participants():
        if p["bank_scope"] == bank_id:
            return p["participant_id"]
    raise KeyError(bank_id)


def deployment_profile(settings: Settings | None = None) -> CountryDeploymentProfile | None:
    s = settings or get_settings()
    data = s.json_value("deployment_profile_json")
    if data is None and not s.is_azure:
        data = {
            "profile_id": "LOCAL-DEV",
            "country": s.factory_country,
            "storage_location": s.factory_region,
            "inference_location": s.factory_region,
            "evaluation_location": s.factory_region,
            "log_location": s.factory_region,
            "recovery_location": s.factory_region,
            "approved_services": ["local"],
            "model_deployment_types": ["Standard", "DataZoneStandard"],
            "model_processing_scope": "apac-datazone",
            "data_classification": "synthetic-only",
            "compliance_record_id": "CR-LOCAL",
            "valid_until": "2027-03-31T00:00:00Z",
        }
    return CountryDeploymentProfile.model_validate(data) if data else None


def bank_profile(bank_id: str | None = None) -> BankProfile:
    import json

    s = get_settings()
    path = s.banks_dir / (bank_id or s.bank_id) / "profile.json"
    return BankProfile.model_validate(json.loads(path.read_text()))


def reset_runtime_caches() -> None:
    for fn in (credential, bank_db, fed_db, artifact_store, evidence_signer, receipt_signer):
        fn.cache_clear()
