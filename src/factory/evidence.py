"""Evidence packages (US-17/18, NFR-10) and the A5 evidence-drafting agent (L4 drafting, human acceptance).

- Manifests list every artifact with SHA-256 and link each claim to artifact ids.
- Missing required artifacts -> status Incomplete; the LLM never fills gaps.
- Packages are sealed with the bank's Key Vault key; verification uses an independently configured trust registry
  and recomputes every artifact digest. Readiness and closure packages are separate versions; a sealed package
  is never rewritten.
- Integrity verification never implies business acceptance: a human reviewer records Accept/Reject.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from factory import obs
from factory.agents.a5_evidence import draft_narrative
from factory.canonical import canonical_json, new_id, sha256_hex, utcnow
from factory.contracts import ClaimStatus, ClosureControl, EvidenceArtifact, EvidenceClaim, EvidenceManifest, Reason, SignedEnvelope
from factory.harness.runtime import Budget, Trace
from factory.signing import Signer, TrustRegistry, sign_payload
from factory.storage import ArtifactStore

REQUIRED_READINESS = ["kit_verification", "suite", "oracle_verdicts", "agent_trace_a2", "drill_results", "catalog", "catalog_review"]
CONTAINER = "evidence"


@dataclass
class VerificationReport:
    ok: bool
    signature_ok: bool
    issuer: str | None
    reasons: list[str] = field(default_factory=list)
    artifact_checks: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def deterministic_claims(facts: dict[str, Any], artifacts: dict[str, EvidenceArtifact]) -> list[EvidenceClaim]:
    claims: list[EvidenceClaim] = []

    def add(text: str, refs: list[str]) -> None:
        present = [r for r in refs if r in artifacts and artifacts[r].present]
        claims.append(EvidenceClaim(claim_id=f"D{len(claims) + 1:02d}", text=text, artifact_refs=present, status=ClaimStatus.VERIFIED if present else ClaimStatus.UNVERIFIED))

    m = facts.get("mandatory") or {}
    if m:
        add(f"Mandatory cases: {m.get('passed')} passed, {m.get('failed')} failed, {m.get('undetermined')} undetermined of {m.get('suite_size')}.", ["oracle_verdicts", "suite"])
    k = facts.get("kit") or {}
    if k:
        add(f"Kit {k.get('kit_version')} verified: {k.get('ok')}.", ["kit_verification"])
    d = facts.get("drill") or {}
    if d:
        add(f"Mandatory drills passed: {d.get('mandatory_passed')}; worst recovery {d.get('worst_recovery_seconds')} s (simulation).", ["drill_results"])
    a2 = facts.get("a2") or {}
    if a2:
        add(f"Adaptive testing executed {a2.get('probes_executed')} probes in {a2.get('plans_used')} plans; coverage is not claimed complete.", ["agent_trace_a2"])
    return claims


async def draft_claims_llm(client: Any, facts: dict[str, Any], artifacts: dict[str, EvidenceArtifact], budget: Budget, trace: Trace) -> tuple[list[EvidenceClaim], list[str], str]:
    data, status = await draft_narrative(client, facts, sorted(a for a, v in artifacts.items() if v.present), budget, trace)
    if status != "drafted":
        return [], [], status
    claims, opens = check_narrative(data, facts, artifacts)
    return claims, opens, status


_ASSERTS_PASS = (
    re.compile(r"\b(?:meet|meets|met|meeting|satisf(?:y|ies|ied|ying)|fulfil(?:l?s|led|ling|l)?)\b.{0,60}\b(?:criteria|criterion|requirements?|gates?|thresholds?)\b", re.I),
    re.compile(r"\b(?:criteria|criterion|requirements?|gates?)\b.{0,30}\b(?:were|was|are|is|been)\s+(?:met|satisfied|fulfilled)\b", re.I),
    re.compile(r"\ball\b.{0,50}\b(?:cases|tests|checks|drills)\b.{0,20}\bpass(?:ed|es|ing)?\b", re.I),
    re.compile(r"\b(?:no|zero|0)\s+(?:\w+\s+){0,2}(?:failures?|failed|failing)\b", re.I),
    re.compile(r"\b(?:drills?|suite)\s+(?:has\s+|have\s+)?passed\b", re.I),
)
_NEGATED = re.compile(r"\b(?:not|never|cannot|without|unmet|nor|neither|fail(?:s|ed|ing)?\s+to)\b|n't\b", re.I)


def contradicts_results(text: str, artifact_refs: list[str], facts: dict[str, Any]) -> bool:
    """True when prose asserts a pass that the recorded results deny. Only downgrades: False never means the prose is right."""
    mandatory, drill = facts.get("mandatory") or {}, facts.get("drill") or {}
    suite_denied = bool(mandatory.get("failed") or mandatory.get("undetermined"))
    drill_denied = drill.get("mandatory_passed") is False
    for clause in re.split(r"[.;,\n]|\b(?:but|however|although|while|whereas)\b", text):
        if not any(p.search(clause) for p in _ASSERTS_PASS) or _NEGATED.search(clause):
            continue
        about_drill = bool(re.search(r"\bdrills?\b", clause, re.I)) or set(artifact_refs) == {"drill_results"}
        if drill_denied if about_drill else suite_denied:
            return True
    return False


def check_narrative(data: dict[str, Any], facts: dict[str, Any], artifacts: dict[str, EvidenceArtifact]) -> tuple[list[EvidenceClaim], list[str]]:
    """Resolving a citation does not establish the truth of free prose; content review stays human."""
    claims = []
    for i, c in enumerate(data.get("claims", []) if isinstance(data.get("claims"), list) else []):
        if not isinstance(c, dict):
            continue
        refs = [r for r in c.get("artifact_refs", []) if isinstance(r, str) and r in artifacts and artifacts[r].present]
        text = str(c.get("text", ""))[:500]
        status = ClaimStatus.CONTRADICTED if contradicts_results(text, refs, facts) else ClaimStatus.UNVERIFIED
        claims.append(EvidenceClaim(claim_id=f"L{i + 1:02d}", text=text, artifact_refs=refs, status=status, origin="llm"))
    opens = [str(x)[:200] for x in (data.get("open_items", []) if isinstance(data.get("open_items"), list) else [])]
    return claims, opens


def build_manifest(
    *,
    run: dict[str, Any],
    artifacts: dict[str, tuple[str, str]],
    facts: dict[str, Any],
    llm_claims: list[EvidenceClaim],
    open_items: list[str],
    kind: str = "readiness",
    version: int = 1,
    supersedes: str | None = None,
    required: list[str] | None = None,
) -> EvidenceManifest:
    req = required if required is not None else REQUIRED_READINESS
    arts: dict[str, EvidenceArtifact] = {}
    for aid, (path, sha) in artifacts.items():
        arts[aid] = EvidenceArtifact(artifact_id=aid, kind=aid, path=path, sha256=sha, required=aid in req)
    for aid in req:
        if aid not in arts:
            arts[aid] = EvidenceArtifact(artifact_id=aid, kind=aid, path="", sha256="", required=True, present=False)
    missing = [a for a in req if not arts[a].present]
    claims = deterministic_claims(facts, arts) + llm_claims
    opens = list(open_items) + [f"missing required artifact: {a}" for a in missing]
    return EvidenceManifest(
        package_id=new_id("pkg"),
        run_id=run["run_id"],
        bank_id=run["bank_scope"],
        kind=kind,  # type: ignore[arg-type]
        version=version,
        supersedes=supersedes,
        kit_version=run.get("kit_version") or "unknown",
        rule_version=facts.get("rule_version", "unknown"),
        gateway_build=run.get("gateway_build") or "unknown",
        model=run.get("model"),
        prompt_version=run.get("prompt_version"),
        harness=run.get("harness"),
        artifacts=list(arts.values()),
        claims=claims,
        open_items=opens,
        status="Incomplete" if missing else "Sealed",
        created_at=utcnow().replace(microsecond=0),
    )


def seal(manifest: EvidenceManifest, signer: Signer, store: ArtifactStore) -> tuple[str, str, SignedEnvelope]:
    env = sign_payload(manifest.model_dump(mode="json"), signer)
    data = canonical_json(env)
    path = f"packages/{manifest.package_id}.json"
    sha = store.put(CONTAINER, path, data)
    return path, sha, env


def verify_package(envelope: SignedEnvelope, trust: TrustRegistry, store: ArtifactStore) -> VerificationReport:
    sig = trust.verify(envelope)
    reasons: list[str] = []
    if not sig.ok:
        reasons.append(sig.reason.value if sig.reason else Reason.SIGNATURE_INVALID.value)
    try:
        manifest = EvidenceManifest.model_validate(envelope.payload)
    except ValidationError:
        obs.event("evidence.invalid_manifest")
        return VerificationReport(ok=False, signature_ok=sig.ok, issuer=sig.issuer, reasons=[*reasons, "InvalidManifest"])
    required = REQUIRED_READINESS if manifest.kind == "readiness" else [*REQUIRED_READINESS, "readiness_manifest", "decision_control"]
    ids = [a.artifact_id for a in manifest.artifacts]
    if len(ids) != len(set(ids)):
        reasons.append("DuplicateArtifactId")
    if set(required) - set(ids):
        reasons.append(Reason.MISSING_ARTIFACT.value)
    if manifest.version < 1 or any(v == "unknown" or not v for v in (manifest.kit_version, manifest.rule_version, manifest.gateway_build)):
        reasons.append("MissingVersion")
    checks = []
    for a in manifest.artifacts:
        if not a.present:
            checks.append({"artifact_id": a.artifact_id, "ok": False, "reason": Reason.MISSING_ARTIFACT.value})
            continue
        try:
            actual = sha256_hex(store.get("runs", a.path))
            ok = actual == a.sha256
            checks.append({"artifact_id": a.artifact_id, "ok": ok, **({} if ok else {"reason": Reason.DIGEST_MISMATCH.value})})
        except Exception as exc:
            obs.event("evidence.artifact_read_failed", error=type(exc).__name__)
            checks.append({"artifact_id": a.artifact_id, "ok": False, "reason": "ArtifactReadFailed"})
    if any(not c["ok"] for c in checks):
        reasons.append(Reason.DIGEST_MISMATCH.value if any(c.get("reason") == Reason.DIGEST_MISMATCH.value for c in checks) else "ArtifactUnavailable")
    dangling = [c.claim_id for c in manifest.claims if any(r not in {a.artifact_id for a in manifest.artifacts} for r in c.artifact_refs)]
    if dangling:
        reasons.append("DanglingClaimReference")
    if any(c.origin == "llm" and c.status == ClaimStatus.VERIFIED for c in manifest.claims):
        reasons.append("UnverifiedProsePromoted")
    if manifest.kind == "closure" and not reasons:
        arts = {a.artifact_id: a for a in manifest.artifacts}
        try:
            source = SignedEnvelope.model_validate_json(store.get("runs", arts["readiness_manifest"].path))
            source_manifest = EvidenceManifest.model_validate(source.payload)
            control = ClosureControl.model_validate_json(store.get("runs", arts["decision_control"].path))
            if (
                source_manifest.kind != "readiness"
                or source_manifest.bank_id != manifest.bank_id
                or source_manifest.run_id != manifest.run_id
                or not verify_package(source, trust, store).ok
                or any((arts[a.artifact_id].path, arts[a.artifact_id].sha256) != (a.path, a.sha256) for a in source_manifest.artifacts if a.artifact_id in REQUIRED_READINESS)
                or control.status != "Complete"
                or not control.snapshot_id
                or not control.snapshot_version
                or not control.criteria_sha256
                or not control.monitoring_observed
                or control.unresolved_alerts
                or control.distinct_approvals < control.cab_quorum
            ):
                reasons.append("ClosureEvidenceIncomplete")
        except (ValidationError, KeyError) as exc:
            obs.event("evidence.invalid_closure", error=type(exc).__name__)
            reasons.append("InvalidClosureReference")
    if manifest.status == "Incomplete":
        reasons.append("PackageIncomplete")
    return VerificationReport(ok=not reasons, signature_ok=sig.ok, issuer=sig.issuer, reasons=reasons, artifact_checks=checks)


def load_envelope(store: ArtifactStore, path: str) -> SignedEnvelope:
    return SignedEnvelope.model_validate(json.loads(store.get(CONTAINER, path)))
