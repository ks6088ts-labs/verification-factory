"""Typed business contracts (PRD 14.1.4). Status enums keep execution, qualification and acceptance apart."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class RunStatus(StrEnum):
    QUEUED = "Queued"
    RUNNING = "Running"
    WAITING_FOR_HUMAN = "WaitingForHuman"
    COMPLETED = "Completed"
    FAILED = "Failed"
    EXPIRED = "Expired"
    CANCELLED = "Cancelled"


TERMINAL_RUN_STATUSES = {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.EXPIRED, RunStatus.CANCELLED}

ALLOWED_TRANSITIONS: dict[RunStatus, set[RunStatus]] = {
    RunStatus.QUEUED: {RunStatus.RUNNING, RunStatus.FAILED, RunStatus.EXPIRED, RunStatus.CANCELLED},
    RunStatus.RUNNING: {
        RunStatus.WAITING_FOR_HUMAN,
        RunStatus.COMPLETED,
        RunStatus.FAILED,
        RunStatus.EXPIRED,
        RunStatus.CANCELLED,
        RunStatus.RUNNING,  # resume after lease loss
    },
    RunStatus.WAITING_FOR_HUMAN: {RunStatus.RUNNING, RunStatus.EXPIRED, RunStatus.CANCELLED},
}


class Qualification(StrEnum):
    UNKNOWN = "Unknown"
    PASSED = "Passed"
    FAILED = "Failed"
    INCOMPLETE = "Incomplete"


class CheckOutcome(StrEnum):
    PASS = "Pass"  # noqa: S105
    FAIL = "Fail"
    INCOMPLETE = "Incomplete"
    ERROR = "Error"
    NOT_APPLICABLE = "NotApplicable"


class Readiness(StrEnum):
    READY = "Ready"
    NOT_READY = "NotReady"
    UNKNOWN = "Unknown"


class ClaimStatus(StrEnum):
    VERIFIED = "Verified"
    UNVERIFIED = "Unverified"
    UNRESOLVED = "Unresolved"
    CONTRADICTED = "Contradicted"


class Reason(StrEnum):
    """Stable reason codes; shared surfaces only ever carry these codes, never free text."""

    BLOCKED_CONFIGURATION = "BlockedConfiguration"
    KIT_REJECTED = "KitRejected"
    SCOPE_DENIED = "ScopeDenied"
    ROLE_DENIED = "RoleDenied"
    SELF_APPROVAL = "SelfApproval"
    AGENT_APPROVAL = "AgentApproval"
    HUMAN_REQUIRED = "HumanRequired"
    DUPLICATE_APPROVAL = "DuplicateApproval"
    CRITERIA_MISMATCH = "CriteriaMismatch"
    STALE_VERSION = "StaleVersion"
    SNAPSHOT_EXPIRED = "SnapshotExpired"
    SNAPSHOT_INVALIDATED = "SnapshotInvalidated"
    NOT_READY = "NotReady"
    PERMIT_INVALID = "PermitInvalid"
    PERMIT_EXPIRED = "PermitExpired"
    PERMIT_REVOKED = "PermitRevoked"
    PERMIT_SELF_ISSUED = "PermitSelfIssued"
    SOD_WAIVED_DEMO = "SoDWaivedDemo"
    RUN_NOT_ACTIVE = "RunNotActive"
    PRODUCTION_TARGET = "ProductionTarget"
    FAULT_NOT_PERMITTED = "FaultNotPermitted"
    LIMIT_EXCEEDED = "LimitExceeded"
    ENV_DIRTY = "EnvironmentNotCleaned"
    BUDGET_EXHAUSTED = "BudgetExhausted"
    TOOL_DENIED = "ToolDenied"
    EXPORT_DENIED = "ExportDenied"
    SUPPRESSED = "Suppressed"
    SIGNATURE_INVALID = "SignatureInvalid"
    UNTRUSTED_ISSUER = "UntrustedIssuer"
    DIGEST_MISMATCH = "DigestMismatch"
    MISSING_ARTIFACT = "MissingArtifact"
    IDEMPOTENCY_CONFLICT = "IdempotencyConflict"
    LEASE_HELD = "LeaseHeld"
    LLM_UNAVAILABLE = "LlmUnavailable"
    STALE_DATA = "StaleData"
    INSUFFICIENT_DATA = "InsufficientData"
    REVIEW_REQUIRED = "ReviewRequired"
    SCHEMA_UNAVAILABLE = "SchemaUnavailable"
    CONTENT_FILTERED = "ContentFiltered"
    HOSTED_AGENT_FAILED = "HostedAgentFailed"
    SANDBOX_UNAVAILABLE = "SandboxUnavailable"
    RETRY_LIMIT = "RetryLimitExceeded"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=False)


# ---------------------------------------------------------------- deployment / bank configuration


class CountryDeploymentProfile(Model):
    profile_id: str
    country: str
    storage_location: str
    inference_location: str
    evaluation_location: str
    log_location: str
    recovery_location: str
    approved_services: list[str]
    model_deployment_types: list[str]
    # Omitted means the strict reading: in-country inference and data that may be real.
    model_processing_scope: Literal["in-country", "apac-datazone"] = "in-country"
    data_classification: Literal["synthetic-only", "restricted"] = "restricted"
    compliance_record_id: str
    valid_until: datetime


class BankProfile(Model):
    bank_id: str
    participant_id: str
    display_name: str
    profile_version: str
    deployment_profile_id: str
    currency: str
    remittance_max_lines: int
    remittance_line_length: int
    legacy_charset: str  # a charset name known to the probe catalogue; new participants need no code change
    bic: str
    peer_bic: str = "CNTRJPJTXXX"
    gateway_build: str
    available_gateway_builds: list[str]
    failover_seconds: float
    secondary_capacity_tps: float
    fallback_capacity_tps: float
    sim_environments: list[str]
    sensitive_terms: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- supply chain


class KitFile(Model):
    path: str
    sha256: str


class KitManifest(Model):
    kit_name: str
    kit_version: str
    publisher_id: str
    builder: str
    created_at: datetime
    schema_set: dict[str, Any]
    files: list[KitFile]


class SignedEnvelope(Model):
    """Detached ES256 signature over the canonical JSON digest of ``payload``."""

    payload: dict[str, Any]
    kid: str
    alg: Literal["ES256"] = "ES256"
    signature: str


# ---------------------------------------------------------------- runs


class RunRequest(Model):
    run_type: Literal["bank-regression", "drill-only", "understanding-only"] = "bank-regression"
    gateway_build: str | None = None
    permit_id: str | None = None
    ai_mode: Literal["hybrid", "agent", "baseline"] = "hybrid"
    model: str | None = None
    idempotency_key: str
    expected_harness_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class StepResult(Model):
    step: str
    status: Literal["Committed", "Skipped", "Failed"]
    qualification: Qualification = Qualification.UNKNOWN
    summary: dict[str, Any] = Field(default_factory=dict)
    artifact_path: str | None = None
    artifact_sha256: str | None = None


class SimPermit(Model):
    permit_id: str
    bank_id: str
    env_id: str
    fault_types: list[str]
    max_intensity: float
    max_duration_s: int
    expires_at: datetime
    approved_by: str


# ---------------------------------------------------------------- shared surfaces


class SharedReadinessReceipt(Model):
    receipt_id: str
    participant_id: str
    kit_version: str
    rule_version: str
    mandatory_total: int
    mandatory_executed: int
    mandatory_passed: int
    mandatory_failed: int
    mandatory_undetermined: int
    drill_passed: bool | None
    drill_recovery_seconds: float | None
    fallback_capacity_tps: float | None
    review_accepted: bool
    readiness: Readiness
    reason_codes: list[str]
    version_token: str
    issued_at: datetime
    expires_at: datetime


class SharedMetricWindow(Model):
    event_id: str
    participant_id: str
    seq: int
    rule_version: str
    window_start: datetime
    window_end: datetime
    event_time: datetime
    collected_time: datetime
    sent_count: int | None
    unexpected_reject_count: int | None
    loss_count: int | None
    duplicate_count: int | None
    integrity_anomaly_count: int | None
    suppressed: bool = False
    missing: bool = False
    schema_version: str = "smw/1"


class WaveSnapshot(Model):
    snapshot_id: str
    wave_id: str
    version: int
    policy_version: str
    kit_version: str
    participants: list[dict[str, Any]]
    readiness: Readiness
    reasons: list[str]
    created_by: str
    created_at: datetime
    expires_at: datetime
    digest: str = ""


class Decision(Model):
    decision_id: str
    snapshot_id: str
    snapshot_version: int
    approver_id: str
    approver_name: str
    outcome: Literal["Approve", "Reject", "Hold"]
    reason: str
    created_at: datetime


class EvidenceArtifact(Model):
    artifact_id: str
    kind: str
    path: str
    sha256: str
    required: bool = True
    present: bool = True


class CatalogReviewRequest(Model):
    state_version: int = Field(ge=1)
    catalog_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["Approved", "Returned"]
    reasons: str = Field(min_length=1, max_length=2000)
    corrections: str = Field(default="", max_length=4000)


class EvidenceVersionRequest(Model):
    idempotency_key: str = Field(min_length=1, max_length=128)
    run_id: str | None = None
    reasons: str = Field(min_length=1, max_length=2000)


class DecisionControl(Model):
    decision_id: str
    outcome: str


class ClosureControl(Model):
    receipt_id: str
    participant_id: str
    snapshot_id: str | None = None
    snapshot_version: int | None = None
    criteria_sha256: str | None = None
    decisions: list[DecisionControl] = Field(default_factory=list)
    monitoring_decisions: list[DecisionControl] = Field(default_factory=list)
    monitoring_observed: bool = False
    unresolved_alerts: int = Field(default=0, ge=0)
    cab_quorum: int = Field(default=2, ge=2)
    distinct_approvals: int = Field(default=0, ge=0)
    status: Literal["Complete", "Incomplete"]


class EvidenceClaim(Model):
    claim_id: str
    text: str
    artifact_refs: list[str]
    status: ClaimStatus = ClaimStatus.VERIFIED
    origin: Literal["deterministic", "llm"] = "deterministic"


class EvidenceManifest(Model):
    package_id: str
    run_id: str
    bank_id: str
    kind: Literal["readiness", "closure"]
    version: int
    supersedes: str | None = None
    kit_version: str
    rule_version: str
    gateway_build: str
    model: str | None
    prompt_version: str | None
    harness: dict[str, str] | None = None
    draft_status: str | None = None
    draft_budget: dict[str, Any] | None = None
    artifacts: list[EvidenceArtifact]
    claims: list[EvidenceClaim]
    open_items: list[str]
    status: Literal["Sealed", "Incomplete"]
    created_at: datetime
