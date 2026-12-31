"""Bank-side services: local review, receipt issuance through the export gate, and the mock-wave metric producer."""

from __future__ import annotations

import random
import threading
import time
from datetime import timedelta
from typing import Any, Protocol

import httpx
from sqlalchemy import func, select, update

from factory import obs
from factory.auth import Principal
from factory.canonical import canonical_json, digest, new_id, sha256_hex, utcnow
from factory.config import get_settings
from factory.contracts import BankProfile, CatalogReviewRequest, ClosureControl, EvidenceManifest, EvidenceVersionRequest, Readiness, Reason, SharedMetricWindow, SharedReadinessReceipt, SignedEnvelope
from factory.db import BankAudit, CatalogReviewRow, EvidencePackageRow, ReceiptIssued, ReviewRow, Run, Step, WaveLocalState
from factory.evidence import VerificationReport, build_manifest, load_envelope, seal, verify_package
from factory.federation.export_gate import ExportGate
from factory.runtime import artifact_store, bank_db, bank_profile, evidence_signer, evidence_trust, participant_for_bank, receipt_signer
from factory.signing import sign_payload

RECEIPT_TTL = timedelta(hours=48)


class FedClient(Protocol):
    def send_receipt(self, env: SignedEnvelope) -> dict[str, Any]: ...

    def revoke_receipt(self, receipt_id: str) -> dict[str, Any]: ...

    def send_window(self, w: SharedMetricWindow) -> dict[str, Any]: ...

    def control(self) -> dict[str, Any]: ...

    def evidence_control(self, receipt_id: str) -> ClosureControl: ...


class HttpFedClient:
    def __init__(self, base_url: str, audience: str) -> None:
        from factory.runtime import credential

        self.base = base_url.rstrip("/")
        self.scope = f"{audience}/.default"
        self.cred = credential()
        self.http = httpx.Client(timeout=15)

    def _h(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.cred.get_token(self.scope).token}"}

    def send_receipt(self, env: SignedEnvelope) -> dict[str, Any]:
        r = self.http.post(f"{self.base}/api/ingest/receipts", json=env.model_dump(mode="json"), headers=self._h())
        r.raise_for_status()
        return dict(r.json())

    def revoke_receipt(self, receipt_id: str) -> dict[str, Any]:
        r = self.http.post(f"{self.base}/api/ingest/receipts/{receipt_id}/revoke", headers=self._h())
        r.raise_for_status()
        return dict(r.json())

    def send_window(self, w: SharedMetricWindow) -> dict[str, Any]:
        r = self.http.post(f"{self.base}/api/ingest/metrics", json=w.model_dump(mode="json"), headers=self._h())
        r.raise_for_status()
        return dict(r.json())

    def control(self) -> dict[str, Any]:
        r = self.http.get(f"{self.base}/api/control/waves", headers=self._h())
        r.raise_for_status()
        return dict(r.json())

    def evidence_control(self, receipt_id: str) -> ClosureControl:
        r = self.http.get(f"{self.base}/api/control/evidence/{receipt_id}", headers=self._h())
        r.raise_for_status()
        return ClosureControl.model_validate(r.json())


class LocalFedClient:
    """In-process federation for local runs; uses the same service objects as the federation portal."""

    def __init__(self, bank_id: str) -> None:
        self.bank_id = bank_id
        self.participant = participant_for_bank(bank_id)
        self.actor = Principal(oid=f"local-{bank_id}-portal-mi", name=f"{bank_id} portal identity", roles={f"Ingest.{bank_id}"}, kind="agent")

    def _fed(self) -> Any:
        from factory.web.fed_app import federation_service

        return federation_service()

    def send_receipt(self, env: SignedEnvelope) -> dict[str, Any]:
        row = self._fed().ingest_receipt(env, self.participant, self.actor)
        return {"receipt_id": row.receipt_id}

    def revoke_receipt(self, receipt_id: str) -> dict[str, Any]:
        return {"revoked": self._fed().revoke_receipt(receipt_id, self.participant, self.actor)}

    def send_window(self, w: SharedMetricWindow) -> dict[str, Any]:
        from factory.monitor.engine import ingest_window
        from factory.runtime import fed_db

        return {"ingested": ingest_window(fed_db(), w)}

    def control(self) -> dict[str, Any]:
        return dict(self._fed().control_info())

    def evidence_control(self, receipt_id: str) -> ClosureControl:
        return self._fed().evidence_control(receipt_id, self.participant)


def fed_client(bank_id: str) -> FedClient:
    s = get_settings()
    if s.is_azure and s.fed_url and s.auth_audience:
        return HttpFedClient(s.fed_url, s.auth_audience)
    return LocalFedClient(bank_id)


# ---------------------------------------------------------------- review and receipts


def review_catalog(bank_id: str, run_id: str, reviewer: Principal, request: CatalogReviewRequest) -> CatalogReviewRow:
    if reviewer.is_agent or not reviewer.has_role(f"Bank.{bank_id}.LegacyExpert"):
        raise PermissionError(Reason.HUMAN_REQUIRED.value)
    if not request.reasons.strip():
        raise ValueError("review reasons required")
    db, store = bank_db(bank_id), artifact_store(bank_id)
    # Separate session so a refusal stays audited: the review session below rolls back on any error.
    with db.session() as s:
        run = s.get(Run, run_id)
        self_review = run is not None and run.requested_by == reviewer.oid
        waived = self_review and get_settings().factory_demo_single_user
        if self_review:
            reason = Reason.SOD_WAIVED_DEMO if waived else Reason.SELF_APPROVAL
            s.add(BankAudit(actor=reviewer.oid, actor_type=reviewer.kind, action="catalog.review", target=run_id, outcome="waived" if waived else "rejected", reason=reason.value))
    if self_review and not waived:
        raise PermissionError(Reason.SELF_APPROVAL.value)
    with db.session() as s:
        run = s.get(Run, run_id)
        step = s.get(Step, (run_id, "a1_understanding"))
        if run is None or step is None:
            raise ValueError("catalog not available")
        if run.bank_scope != bank_id or run.state_version != request.state_version or run.status != "WaitingForHuman" or s.get(Step, (run_id, "a2_mandatory")) is not None:
            raise ValueError(Reason.STALE_VERSION.value)
        if step.artifact_sha256 != request.catalog_sha256 or not step.artifact_path:
            raise ValueError(Reason.DIGEST_MISMATCH.value)
        data = store.get("runs", step.artifact_path)
        if sha256_hex(data) != request.catalog_sha256:
            raise ValueError(Reason.DIGEST_MISMATCH.value)
        version = int(s.scalar(select(func.max(CatalogReviewRow.version)).where(CatalogReviewRow.run_id == run_id)) or 0) + 1
        review_id = new_id("cr")
        record = {"review_id": review_id, "run_id": run_id, "version": version, "reviewer": reviewer.oid, **request.model_dump()}
        path = f"{run_id}/catalog_review-{review_id}.json"
        sha = store.put("runs", path, canonical_json(record))
        row = CatalogReviewRow(
            review_id=review_id,
            run_id=run_id,
            version=version,
            decision=request.decision,
            reviewer=reviewer.oid,
            reasons=request.reasons,
            catalog_sha256=request.catalog_sha256,
            artifact_path=path,
            artifact_sha256=sha,
        )
        changed = s.execute(
            update(Run)
            .where(Run.run_id == run_id, Run.state_version == request.state_version, Run.status == "WaitingForHuman")
            .values(baseline_review_id=review_id if request.decision == "Approved" else None, state_version=Run.state_version + 1)
        )
        if getattr(changed, "rowcount", 0) != 1:
            raise ValueError(Reason.STALE_VERSION.value)
        s.add(row)
        s.add(BankAudit(actor=reviewer.oid, actor_type=reviewer.kind, action="catalog.review", target=run_id, outcome=request.decision))
    obs.event("catalog.review", bank=bank_id, decision=request.decision)
    return row


def verify_registered_package(bank_id: str, pkg: EvidencePackageRow) -> VerificationReport:
    store = artifact_store(bank_id)
    env = load_envelope(store, pkg.manifest_path)
    report = verify_package(env, evidence_trust(bank_id), store)
    if (
        sha256_hex(store.get("evidence", pkg.manifest_path)) != pkg.manifest_sha256
        or env.payload["package_id"] != pkg.package_id
        or env.payload["run_id"] != pkg.run_id
        or env.payload["bank_id"] != bank_id
        or env.payload["kind"] != pkg.kind
        or env.payload["version"] != pkg.version
    ):
        report.ok = False
        report.reasons.append("PackageRegistrationMismatch")
    return report


def revoke_package_receipts(bank_id: str, package_id: str) -> bool:
    db = bank_db(bank_id)
    with db.session() as s:
        for row in s.scalars(select(ReceiptIssued).where(ReceiptIssued.package_id == package_id, ReceiptIssued.status.in_(["Issued", "Superseded"]))):
            row.status = "Revoked"
            row.revoked_at = utcnow()
            row.send_status = "RevokePending"
    return retry_receipt_revocations(bank_id)


def retry_receipt_revocations(bank_id: str) -> bool:
    db = bank_db(bank_id)
    with db.session() as s:
        pending = list(s.scalars(select(ReceiptIssued.receipt_id).where(ReceiptIssued.send_status == "RevokePending")))
    settled = True
    for receipt_id in pending:
        try:
            fed_client(bank_id).revoke_receipt(receipt_id)
        except Exception as exc:
            obs.event("federation.revoke_failed", bank=bank_id, error=type(exc).__name__)
            settled = False
        else:
            with db.session() as s:
                row = s.get(ReceiptIssued, receipt_id)
                assert row is not None
                row.send_status = "Revoked"
    return settled


def revalidate_issued_receipts(bank_id: str) -> bool:
    db = bank_db(bank_id)
    with db.session() as s:
        package_ids = set(s.scalars(select(ReceiptIssued.package_id).where(ReceiptIssued.status == "Issued")))
    for package_id in package_ids:
        with db.session() as s:
            package = s.get(EvidencePackageRow, package_id)
            run = s.get(Run, package.run_id) if package is not None else None
        try:
            valid = (
                package is not None
                and package.review_status == "Accepted"
                and verify_registered_package(bank_id, package).ok
                and run is not None
                and run.profile_snapshot is not None
                and digest(run.profile_snapshot) == digest(bank_profile(bank_id).model_dump(mode="json"))
            )
        except Exception as exc:
            obs.event("evidence.revalidation_unavailable", bank=bank_id, error=type(exc).__name__)
            valid = False
        if not valid and not revoke_package_receipts(bank_id, package_id):
            return False
    return retry_receipt_revocations(bank_id)


def review_package(bank_id: str, package_id: str, reviewer: Principal, decision: str, reasons: str) -> ReviewRow:
    db = bank_db(bank_id)
    if not reviewer.has_role(f"Bank.{bank_id}.Auditor") or reviewer.is_agent:
        raise PermissionError(Reason.ROLE_DENIED.value)
    with db.session() as s:
        pkg = s.get(EvidencePackageRow, package_id)
        if pkg is None:
            raise KeyError(package_id)
        run = s.get(Run, pkg.run_id)
        assert run is not None
        if run.requested_by == reviewer.oid and get_settings().factory_demo_single_user:
            s.add(BankAudit(actor=reviewer.oid, actor_type=reviewer.kind, action="evidence.review", target=package_id, outcome="waived", reason=Reason.SOD_WAIVED_DEMO.value))
        elif run.requested_by == reviewer.oid:
            s.add(BankAudit(actor=reviewer.oid, actor_type=reviewer.kind, action="evidence.review", target=package_id, outcome="rejected", reason=Reason.SELF_APPROVAL.value))
            raise PermissionError(Reason.SELF_APPROVAL.value)
        if pkg.review_status != "Pending":
            raise ValueError("package already reviewed; submit a new version")
    if decision not in ("Accepted", "Rejected") or not reasons.strip():
        raise ValueError("decision and reasons are required")
    report = verify_registered_package(bank_id, pkg)
    if decision == "Accepted" and not report.ok:
        raise ValueError("integrity verification failed; package cannot be accepted: " + ",".join(report.reasons))
    with db.session() as s:
        result = s.execute(update(EvidencePackageRow).where(EvidencePackageRow.package_id == package_id, EvidencePackageRow.review_status == "Pending").values(review_status=decision))
        if getattr(result, "rowcount", 0) != 1:
            raise ValueError("review conflicts with a newer decision or submission")
        row = ReviewRow(review_id=new_id("rev"), package_id=package_id, reviewer=reviewer.oid, reviewer_name=reviewer.name, decision=decision, reasons=reasons[:2000], verification=report.to_dict())
        s.add(row)
        s.add(BankAudit(actor=reviewer.oid, actor_type=reviewer.kind, action="evidence.review", target=package_id, outcome=decision))
    obs.event("evidence.review", bank=bank_id, decision=decision, integrity_ok=report.ok)
    return row


def _save_version(
    bank_id: str, manifest: EvidenceManifest, request_digest: str, actor: Principal, parent: EvidencePackageRow | None = None, consumed: EvidencePackageRow | None = None
) -> EvidencePackageRow:
    db, store = bank_db(bank_id), artifact_store(bank_id)
    with db.session() as s:
        existing = s.get(EvidencePackageRow, manifest.package_id)
        if existing is not None:
            if existing.request_digest != request_digest:
                raise ValueError(Reason.IDEMPOTENCY_CONFLICT.value)
            return existing
        if parent is not None:
            changed = s.execute(
                update(EvidencePackageRow).where(EvidencePackageRow.package_id == parent.package_id, EvidencePackageRow.review_status == parent.review_status).values(review_status="Superseded")
            )
            if parent.review_status not in ("Accepted", "Rejected") or getattr(changed, "rowcount", 0) != 1:
                raise ValueError("submit from the latest reviewed version")
        if consumed is not None and consumed.package_id != (parent.package_id if parent else None) and consumed.review_status != "Superseded":
            changed = s.execute(
                update(EvidencePackageRow).where(EvidencePackageRow.package_id == consumed.package_id, EvidencePackageRow.review_status == consumed.review_status).values(review_status="Superseded")
            )
            if getattr(changed, "rowcount", 0) != 1:
                raise ValueError("replacement run evidence changed during submission")
        path = f"packages/{manifest.package_id}.json"
        if store.exists("evidence", path):
            env = load_envelope(store, path)
            if not evidence_trust(bank_id).verify(env).ok or env.payload != manifest.model_dump(mode="json"):
                raise ValueError("interrupted submission content mismatch")
            sha = sha256_hex(store.get("evidence", path))
        else:
            path, sha, env = seal(manifest, evidence_signer(bank_id), store)
        row = EvidencePackageRow(
            package_id=manifest.package_id,
            run_id=manifest.run_id,
            kind=manifest.kind,
            version=manifest.version,
            status=manifest.status,
            manifest_path=path,
            manifest_sha256=sha,
            kid=env.kid,
            supersedes=manifest.supersedes,
            request_digest=request_digest,
        )
        s.add(row)
        s.add(BankAudit(actor=actor.oid, actor_type=actor.kind, action="evidence.version", target=row.package_id, outcome=manifest.status))
    return row


def resubmit_evidence(bank_id: str, package_id: str, actor: Principal, request: EvidenceVersionRequest) -> EvidencePackageRow:
    if actor.is_agent or not actor.has_role(f"Bank.{bank_id}.Operator"):
        raise PermissionError(Reason.HUMAN_REQUIRED.value)
    if not request.reasons.strip():
        raise ValueError("resubmission reasons required")
    db, store = bank_db(bank_id), artifact_store(bank_id)
    request_digest = digest(request.model_dump())
    new_id_value = f"pkg-{digest([package_id, request.idempotency_key, 'resubmit'])[:12]}"
    with db.session() as s:
        existing = s.get(EvidencePackageRow, new_id_value)
        if existing is not None:
            if existing.request_digest != request_digest:
                raise ValueError(Reason.IDEMPOTENCY_CONFLICT.value)
            return existing
        previous = s.get(EvidencePackageRow, package_id)
        if previous is None or previous.kind != "readiness" or previous.review_status not in ("Accepted", "Rejected"):
            raise ValueError("submit from a reviewed readiness package")
        target_run = s.get(Run, request.run_id or previous.run_id)
        if target_run is None or target_run.status != "Completed" or target_run.bank_scope != bank_id:
            raise ValueError("a completed bank run is required")
        step = s.get(Step, (target_run.run_id, "a5_evidence"))
        if step is None or not step.summary:
            raise ValueError("target run has no evidence")
        base = s.get(EvidencePackageRow, step.summary["package_id"])
        if base is None or not verify_registered_package(bank_id, base).ok:
            raise ValueError("re-execute with corrected inputs; target evidence is invalid")
    manifest = EvidenceManifest.model_validate(load_envelope(store, base.manifest_path).payload)
    manifest.package_id = new_id_value
    manifest.version = previous.version + 1
    manifest.supersedes = previous.package_id
    manifest.open_items.append("Resubmission qualification: " + request.reasons)
    row = _save_version(bank_id, manifest, request_digest, actor, previous, base)
    revoke_package_receipts(bank_id, package_id)
    if base.package_id != package_id:
        revoke_package_receipts(bank_id, base.package_id)
    return row


def create_closure(bank_id: str, package_id: str, actor: Principal, request: EvidenceVersionRequest) -> EvidencePackageRow:
    if actor.is_agent or not actor.has_role(f"Bank.{bank_id}.Operator"):
        raise PermissionError(Reason.HUMAN_REQUIRED.value)
    if request.run_id is not None or not request.reasons.strip():
        raise ValueError("closure binds to its readiness run and requires reasons")
    db, store = bank_db(bank_id), artifact_store(bank_id)
    request_digest = digest(request.model_dump())
    closure_id = f"pkg-{digest([package_id, request.idempotency_key, 'closure'])[:12]}"
    with db.session() as s:
        existing = s.get(EvidencePackageRow, closure_id)
        if existing is not None:
            if existing.request_digest != request_digest:
                raise ValueError(Reason.IDEMPOTENCY_CONFLICT.value)
            return existing
        pkg = s.get(EvidencePackageRow, package_id)
        if pkg is None or pkg.kind != "readiness" or pkg.review_status != "Accepted" or not verify_registered_package(bank_id, pkg).ok:
            raise ValueError("current accepted readiness evidence required")
        previous = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == pkg.run_id, EvidencePackageRow.kind == "closure").order_by(EvidencePackageRow.version.desc()))
        if previous is not None and previous.review_status not in ("Accepted", "Rejected"):
            raise ValueError("review the previous closure before submitting a new version")
        receipt = s.scalar(
            select(ReceiptIssued).where(ReceiptIssued.package_id == package_id, ReceiptIssued.status == "Issued", ReceiptIssued.send_status == "Sent").order_by(ReceiptIssued.issued_at.desc())
        )
        source = EvidenceManifest.model_validate(load_envelope(store, pkg.manifest_path).payload)
        control = ClosureControl(receipt_id=receipt.receipt_id if receipt else "", participant_id=participant_for_bank(bank_id), status="Incomplete")
    if receipt is not None:
        control = fed_client(bank_id).evidence_control(receipt.receipt_id)
        if control.receipt_id != receipt.receipt_id or control.participant_id != participant_for_bank(bank_id):
            raise ValueError(Reason.SCOPE_DENIED.value)
    artifacts = {a.artifact_id: (a.path, a.sha256) for a in source.artifacts if a.present}
    readiness_path = f"{source.run_id}/closure-{closure_id}-readiness.json"
    artifacts["readiness_manifest"] = (readiness_path, store.put("runs", readiness_path, store.get("evidence", pkg.manifest_path)))
    if control.status == "Complete":
        control_path = f"{source.run_id}/closure-{closure_id}-control.json"
        data = canonical_json(control)
        if store.exists("runs", control_path) and store.get("runs", control_path) != data:
            raise ValueError("closure control changed; use a new idempotency key")
        artifacts["decision_control"] = (control_path, store.put("runs", control_path, data))
    manifest = build_manifest(
        run={
            "run_id": source.run_id,
            "bank_scope": bank_id,
            "kit_version": source.kit_version,
            "gateway_build": source.gateway_build,
            "model": source.model,
            "prompt_version": source.prompt_version,
            "harness": source.harness,
        },
        artifacts=artifacts,
        facts={"rule_version": source.rule_version},
        llm_claims=[],
        open_items=[request.reasons],
        kind="closure",
        required=[*artifacts, "decision_control"],
        version=previous.version + 1 if previous else 1,
        supersedes=previous.package_id if previous else None,
    )
    manifest.package_id = closure_id
    manifest.created_at = source.created_at
    return _save_version(bank_id, manifest, request_digest, actor, previous)


def build_receipt(bank_id: str, package_id: str) -> SharedReadinessReceipt:
    db = bank_db(bank_id)
    with db.session() as s:
        pkg = s.get(EvidencePackageRow, package_id)
        if pkg is None:
            raise KeyError(package_id)
        if pkg.kind != "readiness":
            raise ValueError("closure evidence cannot issue readiness receipts")
        if pkg.review_status == "Superseded":
            raise ValueError(Reason.STALE_VERSION.value)
        run = s.get(Run, pkg.run_id)
        assert run is not None
        steps = {st.step: st for st in s.scalars(select(Step).where(Step.run_id == run.run_id))}
        review_accepted = pkg.review_status == "Accepted"
        m = (steps["a2_mandatory"].summary or {}) if "a2_mandatory" in steps else {}
        d = (steps["a3_drill"].summary or {}) if "a3_drill" in steps else {}
        kit_version = run.kit_version or "unknown"
        # A run left Incomplete by its own finalize step (for example an AI agent stopped on budget exhaustion) is not a
        # complete passing result, even when the mandatory suite and drills passed.
        incomplete = pkg.status != "Sealed" or run.qualification not in ("Passed", "Failed")
    reasons = []
    frozen_profile = BankProfile.model_validate(run.profile_snapshot) if run.profile_snapshot is not None else None
    if frozen_profile is None or digest(run.profile_snapshot) != digest(bank_profile(bank_id).model_dump(mode="json")):
        reasons.append("PROFILE_CHANGED")
    if not verify_registered_package(bank_id, pkg).ok:
        reasons.append("EVIDENCE_INVALID")
    total, passed, failed, und = int(m.get("suite_size", 0)), int(m.get("passed", 0)), int(m.get("failed", 0)), int(m.get("undetermined", 0))
    executed = int(m.get("executed", 0))
    if failed:
        reasons.append("MANDATORY_FAILED")
    if und or executed < total or not total:
        reasons.append("MANDATORY_UNDETERMINED")
    drill_passed = d.get("mandatory_passed")
    if drill_passed is None:
        reasons.append("DRILL_MISSING")
    elif not drill_passed:
        reasons.append("DRILL_FAILED")
    if not review_accepted:
        reasons.append("REVIEW_PENDING" if pkg.review_status == "Pending" else "REVIEW_REJECTED")
    if incomplete:
        reasons.append("EVIDENCE_INCOMPLETE")
    readiness = Readiness.NOT_READY if any(r in reasons for r in ("MANDATORY_FAILED", "DRILL_FAILED", "REVIEW_REJECTED")) else Readiness.UNKNOWN if reasons else Readiness.READY
    now = utcnow().replace(microsecond=0)
    return SharedReadinessReceipt(
        receipt_id=new_id("rcpt"),
        participant_id=participant_for_bank(bank_id),
        kit_version=kit_version,
        rule_version="1.0.0",
        mandatory_total=total,
        mandatory_executed=executed,
        mandatory_passed=passed,
        mandatory_failed=failed,
        mandatory_undetermined=und,
        drill_passed=drill_passed,
        drill_recovery_seconds=d.get("worst_recovery_seconds"),
        fallback_capacity_tps=frozen_profile.fallback_capacity_tps if frozen_profile is not None else None,
        review_accepted=review_accepted,
        readiness=readiness,
        reason_codes=reasons,
        version_token=new_id("vt"),
        issued_at=now,
        expires_at=now + RECEIPT_TTL,
    )


def issue_receipt(bank_id: str, package_id: str, actor: Principal, *, tamper: dict[str, Any] | None = None) -> dict[str, Any]:
    """Shares a signed receipt. ``tamper`` exists only for negative tests (adds a forbidden field before the gate)."""
    if not actor.has_role(f"Bank.{bank_id}.Operator") or actor.is_agent:
        raise PermissionError(Reason.ROLE_DENIED.value)
    receipt = build_receipt(bank_id, package_id)
    if any(reason in receipt.reason_codes for reason in ("EVIDENCE_INVALID", "PROFILE_CHANGED")):
        settled = revoke_package_receipts(bank_id, package_id)
        obs.event("evidence.receipt_denied", bank=bank_id, reason=",".join(receipt.reason_codes))
        return {"sent": False, "readiness": Readiness.UNKNOWN.value, "reasons": receipt.reason_codes, "send_status": "Denied" if settled else "RevokePending"}
    if not retry_receipt_revocations(bank_id):
        return {"sent": False, "readiness": Readiness.UNKNOWN.value, "reasons": ["REVOCATION_PENDING"], "send_status": "RevokePending"}
    payload = receipt.model_dump(mode="json")
    if tamper:
        payload.update(tamper)
    profile = bank_profile(bank_id)
    gate = ExportGate(get_settings().kit_dir, profile.sensitive_terms)
    db = bank_db(bank_id)
    result = gate.check("receipt", payload, db=db, population_key=f"receipt:{package_id}")
    if not result.allowed:
        with db.session() as s:
            s.add(ReceiptIssued(receipt_id=receipt.receipt_id, package_id=package_id, status="Denied", payload={"reasons": result.reasons}, send_status="NotSent"))
        return {"sent": False, "reasons": result.reasons, "readiness": receipt.readiness.value}
    env = sign_payload(result.payload, receipt_signer(bank_id))
    with db.session() as s:
        prev = list(s.scalars(select(ReceiptIssued).where(ReceiptIssued.status == "Issued")))
        s.add(ReceiptIssued(receipt_id=receipt.receipt_id, package_id=package_id, status="Issued", payload=result.payload, send_status="Pending"))
    send_status = "Sent"
    try:
        fed_client(bank_id).send_receipt(env)
    except Exception as exc:
        send_status = "Failed"
        obs.event("federation.send_failed", bank=bank_id, error=type(exc).__name__)
    with db.session() as s:
        row = s.get(ReceiptIssued, receipt.receipt_id)
        assert row is not None
        row.send_status = send_status
        for p in prev:
            old = s.get(ReceiptIssued, p.receipt_id)
            if old is not None and send_status == "Sent":
                old.status = "Superseded"
    return {"sent": send_status == "Sent", "receipt_id": receipt.receipt_id, "readiness": receipt.readiness.value, "reason_codes": receipt.reason_codes, "send_status": send_status}


# ---------------------------------------------------------------- mock wave producer


class WaveProducer:
    """Simulated cutover traffic for an approved wave. Emits one SharedMetricWindow per heartbeat interval."""

    def __init__(self, bank_id: str) -> None:
        self.bank_id = bank_id
        self.participant = participant_for_bank(bank_id)
        self.gate = ExportGate(get_settings().kit_dir, bank_profile(bank_id).sensitive_terms)
        self.rng = random.Random(hash(bank_id) & 0xFFFF)
        self._stop = threading.Event()

    def _local(self) -> WaveLocalState:
        db = bank_db(self.bank_id)
        with db.session() as s:
            st = s.get(WaveLocalState, "current")
            if st is None:
                st = WaveLocalState(wave_id="current", status="Idle", seq=0)
                s.add(st)
                s.flush()
            s.expunge(st)
            return st

    def set_injection(self, mode: str | None) -> None:
        with bank_db(self.bank_id).session() as s:
            st = s.get(WaveLocalState, "current")
            if st is None:
                st = WaveLocalState(wave_id="current", status="Idle", seq=0)
                s.add(st)
            st.injected = mode
            st.updated_at = utcnow()
        obs.event("wave.injection", bank=self.bank_id, mode=mode or "none")

    def step(self) -> dict[str, Any] | None:
        s = get_settings()
        if not revalidate_issued_receipts(self.bank_id):
            return {"sent": False, "reasons": ["REVOCATION_PENDING"]}
        try:
            control = fed_client(self.bank_id).control()
        except Exception as exc:
            obs.event("federation.control_unavailable", bank=self.bank_id, error=type(exc).__name__)
            return {"sent": False, "reasons": ["CONTROL_UNAVAILABLE"]}
        local = self._local()
        active = control.get("status") in ("Approved", "InCutover", "Suspended")
        with bank_db(self.bank_id).session() as ss:
            st = ss.get(WaveLocalState, "current")
            assert st is not None
            st.status = "Cutover" if active else "Idle"
            st.snapshot_id = control.get("snapshot_id")
            if active and st.started_at is None:
                st.started_at = utcnow()
        if not active or local.injected == "heartbeat_stop":
            return None
        now = utcnow()
        sent = self.rng.randint(400, 600)
        if local.injected == "small_population":
            sent = self.rng.randint(1, 9)
        rejects = int(sent * 0.004)
        loss = dup = integrity = 0
        if local.injected == "reject_spike":
            rejects = int(sent * 0.03)
        if local.injected == "integrity":
            dup = 1
        seq = local.seq + 1
        payload = {
            "event_id": f"{self.participant}-{seq:08d}",
            "participant_id": self.participant,
            "seq": seq,
            "rule_version": "1.0.0",
            "window_start": (now - timedelta(seconds=s.heartbeat_interval_s)).isoformat(),
            "window_end": now.isoformat(),
            "event_time": now.isoformat(),
            "collected_time": utcnow().isoformat(),
            "sent_count": sent,
            "unexpected_reject_count": rejects,
            "loss_count": loss,
            "duplicate_count": dup,
            "integrity_anomaly_count": integrity,
            "suppressed": False,
            "missing": False,
            "schema_version": "smw/1",
        }
        result = self.gate.check("metric", payload)
        with bank_db(self.bank_id).session() as ss:
            st = ss.get(WaveLocalState, "current")
            assert st is not None
            st.seq = seq
        if not result.allowed:
            return {"sent": False, "reasons": result.reasons}
        w = SharedMetricWindow.model_validate(result.payload)
        try:
            fed_client(self.bank_id).send_window(w)
        except Exception as exc:
            obs.event("federation.send_failed", bank=self.bank_id, error=type(exc).__name__)
            return {"sent": False, "error": type(exc).__name__}
        return {"sent": True, "seq": seq, "suppressed": w.suppressed}

    def loop(self) -> None:
        interval = get_settings().heartbeat_interval_s
        while not self._stop.is_set():
            try:
                self.step()
            except Exception as exc:  # keep producing; failures surface as staleness at the federation
                obs.event("wave.producer_error", bank=self.bank_id, error=type(exc).__name__)
            time.sleep(interval)

    def stop(self) -> None:
        self._stop.set()
