"""US-01/02/10/12/14/17/18/19 and NFR-07/08/10/11 via the evidence harness in isolated stores."""

from __future__ import annotations

import json
from datetime import timedelta

import httpx
import pytest

from factory.eval import harness


def _ok(data):
    assert data["verdict"] == "pass", json.dumps(data, indent=1, default=str)[:3000]


def test_kit_supply_chain(env, tmp_path):
    from factory.config import get_settings

    _ok(harness._ev_kit(tmp_path / "ev", get_settings().kit_dir, env))


def test_drills_and_permits(env, tmp_path):
    _ok(harness._ev_drill(tmp_path / "ev"))


def test_stop_injection_recovery(env, tmp_path):
    from factory.orchestrator import STEPS

    evidence = harness._ev_recovery(tmp_path / "ev")
    assert len(evidence["actual"]) == 2 * len(STEPS)
    _ok(evidence)


@pytest.mark.parametrize("corrupt", [False, True])
def test_interrupted_evidence_preserves_incomplete_or_refuses_corruption(env, monkeypatch, corrupt):
    from sqlalchemy import select

    from factory import orchestrator
    from factory.canonical import canonical_json
    from factory.config import get_settings
    from factory.contracts import RunRequest
    from factory.db import EvidencePackageRow, Run, Step
    from factory.evidence import load_envelope
    from factory.runtime import artifact_store, bank_db
    from factory.sandbox import SandboxError

    if not corrupt:

        def unavailable(*args):
            raise SandboxError("synthetic candidate boundary unavailable")

        monkeypatch.setattr(orchestrator, "run_mandatory", unavailable)
    db = bank_db("bank-a")
    run, _ = orchestrator.create_run(db, "bank-a", RunRequest(ai_mode="baseline", permit_id=harness._permit("bank-a"), idempotency_key="incomplete-recovery"), "requester", "Requester")
    settings = get_settings()
    settings.fault_inject = "before_commit:a5_evidence"
    with pytest.raises(orchestrator.InjectedStop):
        harness.complete_synthetic_run(orchestrator.Orchestrator("bank-a"), run.run_id)
    settings.fault_inject = None
    store = artifact_store("bank-a")
    path = store.list("evidence", "packages/")[0]
    if corrupt:
        envelope = load_envelope(store, path)
        envelope.payload["open_items"].append("changed after sealing")
        store.put("evidence", path, canonical_json(envelope))
    outcome = harness.complete_synthetic_run(orchestrator.Orchestrator("bank-a"), run.run_id)
    with db.session() as s:
        final = s.get(Run, run.run_id)
        assert final.qualification == "Incomplete"
        if corrupt:
            assert outcome.value == "Failed" and final.reason == "DigestMismatch"
        else:
            pkg = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == run.run_id))
            assert outcome.value == "Completed" and pkg.status == "Incomplete"
            assert s.get(Step, (run.run_id, "a5_evidence")).summary["package_id"] == pkg.package_id
            assert store.list("evidence", "packages/") == [path]


def test_evidence_tamper_detection(env, tmp_path):
    _ok(harness._ev_evidence(tmp_path / "ev"))


def test_free_prose_is_not_verified_by_matching_numbers_or_citations():
    from factory.contracts import EvidenceArtifact
    from factory.evidence import check_narrative

    facts = {"mandatory": {"suite_size": 200, "passed": 195, "failed": 5}, "drill": {"mandatory_passed": False}}
    artifacts = {"oracle_verdicts": EvidenceArtifact(artifact_id="oracle_verdicts", kind="oracle_verdicts", path="run/oracle.json", sha256="0" * 64)}
    claims, _ = check_narrative(
        {"claims": [{"text": text, "artifact_refs": ["oracle_verdicts"]} for text in ("All 200 cases passed.", "The drill passed and migration is approved.")]},
        facts,
        artifacts,
    )
    assert [c.status for c in claims] == ["Contradicted", "Contradicted"]
    assert all(c.artifact_refs == ["oracle_verdicts"] for c in claims)


@pytest.mark.parametrize(
    ("text", "refs", "failed", "drill_passed", "status"),
    [
        # Observed on 2026-12-19: 20 failures described as meeting the pass criteria.
        ("The suite ran 200 tests, passing 180 and failing 20, with no undetermined results, meeting the mandatory pass criteria.", ["suite"], 20, True, "Contradicted"),
        ("The drill results confirm that the mandatory pass criteria were met.", ["drill_results"], 20, True, "Unverified"),
        ("The drill results confirm that the mandatory pass criteria were met.", ["drill_results"], 0, False, "Contradicted"),
        ("The suite recorded 20 failures and does not meet the mandatory pass criteria.", ["suite"], 20, True, "Unverified"),
        ("The mandatory pass criteria were met.", ["suite"], 0, True, "Unverified"),
        ("There were no failures.", ["suite"], 20, True, "Contradicted"),
    ],
)
def test_prose_asserting_a_pass_the_results_deny_is_contradicted(text, refs, failed, drill_passed, status):
    from factory.contracts import EvidenceArtifact
    from factory.evidence import check_narrative

    facts = {"mandatory": {"suite_size": 200, "passed": 200 - failed, "failed": failed, "undetermined": 0}, "drill": {"mandatory_passed": drill_passed}}
    artifacts = {a: EvidenceArtifact(artifact_id=a, kind=a, path=f"run/{a}.json", sha256="0" * 64) for a in ("suite", "drill_results")}
    claims, _ = check_narrative({"claims": [{"text": text, "artifact_refs": refs}]}, facts, artifacts)
    assert [c.status for c in claims] == [status]


def test_catalog_returns_and_confirmations_gate_the_fixed_baseline(env):
    from factory.auth import Principal
    from factory.bank_services import review_catalog
    from factory.contracts import CatalogReviewRequest, RunRequest
    from factory.db import CatalogReviewRow, Run, Step
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import bank_db

    db = bank_db("bank-a")
    run, _ = create_run(db, "bank-a", RunRequest(ai_mode="baseline", permit_id=harness._permit("bank-a"), idempotency_key="expert-gate"), "requester", "Requester")
    orch = Orchestrator("bank-a")
    expert = Principal("expert", "Expert", {"Bank.bank-a.LegacyExpert"})
    assert orch.process(run.run_id).value == "WaitingForHuman"
    with db.session() as s:
        waiting, step = s.get(Run, run.run_id), s.get(Step, (run.run_id, "a1_understanding"))
        assert s.get(Step, (run.run_id, "a2_mandatory")) is None
    body = CatalogReviewRequest(
        state_version=waiting.state_version,
        catalog_sha256=step.artifact_sha256,
        decision="Returned",
        reasons="investigate runtime dependency",
        corrections="Retain runtime-only dependency as unresolved",
    )
    with pytest.raises(ValueError, match="DigestMismatch"):
        review_catalog("bank-a", run.run_id, expert, body.model_copy(update={"catalog_sha256": "0" * 64}))
    returned = review_catalog("bank-a", run.run_id, expert, body)
    assert orch.process(run.run_id).value == "WaitingForHuman"
    with db.session() as s:
        waiting = s.get(Run, run.run_id)
    approved = review_catalog("bank-a", run.run_id, expert, body.model_copy(update={"state_version": waiting.state_version, "decision": "Approved"}))
    assert (returned.version, approved.version) == (1, 2)
    assert orch.process(run.run_id).value == "Completed"
    with db.session() as s:
        assert s.get(Step, (run.run_id, "a2_mandatory")).summary["baseline_review_id"] == approved.review_id
        assert s.get(CatalogReviewRow, returned.review_id).decision == "Returned"


@pytest.mark.parametrize("demo", [False, True])
def test_requester_cannot_review_own_catalog_unless_demo_waiver(env, monkeypatch, demo):
    from sqlalchemy import select

    from factory.auth import Principal
    from factory.bank_services import review_catalog
    from factory.config import reset_settings_cache
    from factory.contracts import CatalogReviewRequest, RunRequest
    from factory.db import BankAudit, Run, Step
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import bank_db

    if demo:
        monkeypatch.setenv("FACTORY_DEMO_SINGLE_USER", "true")
        reset_settings_cache()
    db = bank_db("bank-a")
    run, _ = create_run(db, "bank-a", RunRequest(ai_mode="baseline", permit_id=harness._permit("bank-a"), idempotency_key=f"self-review-{demo}"), "requester", "Requester")
    assert Orchestrator("bank-a").process(run.run_id).value == "WaitingForHuman"
    with db.session() as s:
        waiting, step = s.get(Run, run.run_id), s.get(Step, (run.run_id, "a1_understanding"))
    body = CatalogReviewRequest(state_version=waiting.state_version, catalog_sha256=step.artifact_sha256, decision="Approved", reasons="own run")
    requester_expert = Principal("requester", "Requester", {"Bank.bank-a.Operator", "Bank.bank-a.LegacyExpert"})
    if demo:
        assert review_catalog("bank-a", run.run_id, requester_expert, body).decision == "Approved"
    else:
        with pytest.raises(PermissionError, match="SelfApproval"):
            review_catalog("bank-a", run.run_id, requester_expert, body)
    with db.session() as s:
        audit = s.scalar(select(BankAudit).where(BankAudit.action == "catalog.review", BankAudit.reason.is_not(None)))
        assert (audit.outcome, audit.reason) == (("waived", "SoDWaivedDemo") if demo else ("rejected", "SelfApproval"))
        assert (s.get(Run, run.run_id).baseline_review_id is not None) is demo
    reset_settings_cache()


def test_kit_change_during_human_wait_is_rejected_before_testing(env):
    from factory.contracts import RunRequest
    from factory.db import Run, Step
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import bank_db

    db = bank_db("bank-a")
    run, _ = create_run(db, "bank-a", RunRequest(ai_mode="baseline", permit_id=harness._permit("bank-a"), idempotency_key="kit-wait"), "requester", "Requester")
    orch = Orchestrator("bank-a")
    assert orch.process(run.run_id).value == "WaitingForHuman"
    kit_file = env / "kit" / "KIT.json"
    manifest = json.loads(kit_file.read_text())
    manifest["version"] = "tampered"
    kit_file.write_text(json.dumps(manifest))
    assert orch.process(run.run_id).value == "Failed"
    with db.session() as s:
        assert s.get(Run, run.run_id).reason == "KitRejected"
        assert s.get(Step, (run.run_id, "a2_mandatory")) is None


@pytest.mark.parametrize("artifact", ["catalog", "review"])
def test_confirmed_catalog_and_review_bytes_cannot_change_on_resume(env, artifact):
    from factory.auth import Principal
    from factory.bank_services import review_catalog
    from factory.contracts import CatalogReviewRequest, RunRequest
    from factory.db import Run, Step
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import artifact_store, bank_db

    db, store = bank_db("bank-a"), artifact_store("bank-a")
    run, _ = create_run(db, "bank-a", RunRequest(ai_mode="baseline", permit_id=harness._permit("bank-a"), idempotency_key="catalog-byte-change"), "requester", "Requester")
    orch = Orchestrator("bank-a")
    assert orch.process(run.run_id).value == "WaitingForHuman"
    with db.session() as s:
        waiting, step = s.get(Run, run.run_id), s.get(Step, (run.run_id, "a1_understanding"))
    reviewed = review_catalog(
        "bank-a",
        run.run_id,
        Principal("expert", "Expert", {"Bank.bank-a.LegacyExpert"}),
        CatalogReviewRequest(state_version=waiting.state_version, catalog_sha256=step.artifact_sha256, decision="Approved", reasons="checked fixed bytes"),
    )
    path = step.artifact_path if artifact == "catalog" else reviewed.artifact_path
    store.put("runs", path, store.get("runs", path) + b"\n")
    assert orch.process(run.run_id).value == "Failed"
    with db.session() as s:
        assert s.get(Run, run.run_id).reason == "StaleVersion"
        assert s.get(Step, (run.run_id, "a2_mandatory")) is None


def test_profile_change_cannot_relabel_an_accepted_run_or_receipt(approved_wave, monkeypatch):
    from sqlalchemy import select

    from factory import bank_services
    from factory.auth import Principal
    from factory.db import EvidencePackageRow, ReceiptIssued
    from factory.runtime import bank_db

    profile_reader = bank_services.bank_profile
    original = profile_reader("bank-a")
    monkeypatch.setattr(
        bank_services,
        "bank_profile",
        lambda bank: original.model_copy(update={"fallback_capacity_tps": original.fallback_capacity_tps + 100}) if bank == "bank-a" else profile_reader(bank),
    )
    db = bank_db("bank-a")
    with db.session() as s:
        pkg = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.kind == "readiness"))
        receipt_id = s.scalar(select(ReceiptIssued.receipt_id).where(ReceiptIssued.package_id == pkg.package_id))
    frozen = bank_services.build_receipt("bank-a", pkg.package_id)
    assert frozen.fallback_capacity_tps == original.fallback_capacity_tps
    assert frozen.readiness == "Unknown" and "PROFILE_CHANGED" in frozen.reason_codes
    operator = Principal("operator", "Operator", {"Bank.bank-a.Operator"})
    assert not bank_services.issue_receipt("bank-a", pkg.package_id, operator)["sent"]
    with db.session() as s:
        assert s.get(ReceiptIssued, receipt_id).status == "Revoked"


def test_incomplete_run_cannot_share_a_ready_receipt(env):
    """An AI agent stopping early leaves the run Incomplete; its receipt must not tell the federation Ready."""
    from sqlalchemy import select, update

    from factory import bank_services
    from factory.auth import Principal
    from factory.db import EvidencePackageRow, Run
    from factory.runtime import bank_db
    from factory.web.fed_app import federation_service

    run_id = harness._run("bank-a", "gw-a-2.1", harness._permit("bank-a"))
    db = bank_db("bank-a")
    with db.session() as s:
        package_id = s.scalar(select(EvidencePackageRow.package_id).where(EvidencePackageRow.run_id == run_id))
        s.execute(update(Run).where(Run.run_id == run_id).values(qualification="Incomplete"))
    bank_services.review_package("bank-a", package_id, Principal("auditor", "Auditor", {"Bank.bank-a.Auditor"}), "Accepted", "integrity verified")
    receipt = bank_services.build_receipt("bank-a", package_id)
    assert (receipt.mandatory_failed, receipt.drill_passed, receipt.review_accepted) == (0, True, True)
    assert receipt.readiness == "Unknown" and receipt.reason_codes == ["EVIDENCE_INCOMPLETE"]
    assert bank_services.issue_receipt("bank-a", package_id, Principal("requester", "Requester", {"Bank.bank-a.Operator"}))["sent"]
    status = next(st for st in federation_service().wave_status()[1] if st.participant_id == "P-7F3A")
    assert status.readiness.value == "Unknown" and "EVIDENCE_INCOMPLETE" in status.reasons


def test_a_failed_extra_test_is_recorded_but_does_not_stop_the_bank(env, monkeypatch):
    """Records a known gap (docs/validation.md, "What round 4 teaches"): only mandatory tests and drills gate readiness."""
    from sqlalchemy import select

    from factory import bank_services, orchestrator
    from factory.auth import Principal
    from factory.contracts import RunRequest
    from factory.db import EvidencePackageRow, Run, Step
    from factory.evidence import load_envelope
    from factory.runtime import artifact_store, bank_db

    read_profile = orchestrator.bank_profile
    for module in (orchestrator, bank_services):
        monkeypatch.setattr(module, "bank_profile", lambda bank: read_profile(bank).model_copy(update={"available_gateway_builds": ["gw-a-2.2"]}))
    db = bank_db("bank-a")
    request = RunRequest(ai_mode="baseline", gateway_build="gw-a-2.2", permit_id=harness._permit("bank-a"), idempotency_key="extra-test-fails")
    run, _ = orchestrator.create_run(db, "bank-a", request, "requester", "Requester")
    harness.complete_synthetic_run(orchestrator.Orchestrator("bank-a"), run.run_id)
    with db.session() as s:
        extra = s.get(Step, (run.run_id, "a2_adaptive")).summary
        package = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == run.run_id))
        assert s.get(Run, run.run_id).qualification == "Passed"
    assert extra["probes_failed"] == 1 and extra["derived_defects"][0]["rule_id"] == "MAP-ID-01"
    manifest = load_envelope(artifact_store("bank-a"), package.manifest_path).payload
    assert manifest["open_items"] == [] and not any("MAP-ID-01" in claim["text"] for claim in manifest["claims"])
    bank_services.review_package("bank-a", package.package_id, Principal("auditor", "Auditor", {"Bank.bank-a.Auditor"}), "Accepted", "integrity verified")
    receipt = bank_services.build_receipt("bank-a", package.package_id)
    assert receipt.readiness == "Ready" and receipt.reason_codes == []


@pytest.mark.parametrize("change", ["empty", "duplicate", "missing_required"])
def test_signature_does_not_replace_independent_mandatory_checks(env, change):
    from sqlalchemy import select

    from factory.db import EvidencePackageRow
    from factory.evidence import load_envelope, verify_package
    from factory.runtime import artifact_store, bank_db, evidence_signer, evidence_trust
    from factory.signing import sign_payload

    run_id = harness._run("bank-a", "gw-a-2.1", harness._permit("bank-a"))
    with bank_db("bank-a").session() as s:
        path = s.scalar(select(EvidencePackageRow.manifest_path).where(EvidencePackageRow.run_id == run_id))
    store = artifact_store("bank-a")
    payload = load_envelope(store, path).payload
    if change == "empty":
        payload["artifacts"] = []
    elif change == "duplicate":
        payload["artifacts"].append(payload["artifacts"][0])
    else:
        payload["artifacts"] = [a for a in payload["artifacts"] if a["artifact_id"] != "suite"]
    report = verify_package(sign_payload(payload, evidence_signer("bank-a")), evidence_trust("bank-a"), store)
    assert report.signature_ok and not report.ok


def test_changed_accepted_evidence_cannot_issue_ready_and_revokes_old_receipt(env):
    from sqlalchemy import select

    from factory.auth import Principal
    from factory.bank_services import WaveProducer, issue_receipt, review_package
    from factory.db import EvidencePackageRow, ReceiptIssued
    from factory.evidence import load_envelope
    from factory.runtime import artifact_store, bank_db

    run_id = harness._run("bank-a", "gw-a-2.1", harness._permit("bank-a"))
    db = bank_db("bank-a")
    with db.session() as s:
        pkg = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == run_id))
    auditor = Principal("auditor", "Auditor", {"Bank.bank-a.Auditor"})
    operator = Principal("operator", "Operator", {"Bank.bank-a.Operator"})
    review_package("bank-a", pkg.package_id, auditor, "Accepted", "checked")
    issued = issue_receipt("bank-a", pkg.package_id, operator)
    assert issued["sent"] and issued["readiness"] == "Ready"
    store = artifact_store("bank-a")
    artifact = next(a for a in load_envelope(store, pkg.manifest_path).payload["artifacts"] if a["artifact_id"] == "oracle_verdicts")
    store.put("runs", artifact["path"], store.get("runs", artifact["path"]).replace(b"Passed", b"Failed", 1))
    WaveProducer("bank-a").step()
    denied = issue_receipt("bank-a", pkg.package_id, operator)
    assert not denied["sent"] and denied["readiness"] == "Unknown"
    with db.session() as s:
        assert s.get(ReceiptIssued, issued["receipt_id"]).status == "Revoked"


def test_failed_receipt_withdrawal_blocks_new_ready_until_retry(approved_wave, monkeypatch):
    from sqlalchemy import select

    from factory import bank_services
    from factory.auth import Principal
    from factory.db import EvidencePackageRow, ReceiptIssued
    from factory.evidence import load_envelope
    from factory.runtime import artifact_store, bank_db

    db, store = bank_db("bank-a"), artifact_store("bank-a")
    with db.session() as s:
        pkg = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.kind == "readiness"))
        receipt_id = s.scalar(select(ReceiptIssued.receipt_id).where(ReceiptIssued.package_id == pkg.package_id))
    artifact = load_envelope(store, pkg.manifest_path).payload["artifacts"][0]
    store.put("runs", artifact["path"], b"changed")

    class UnavailableFederation:
        def revoke_receipt(self, receipt_id):
            raise httpx.TimeoutException("synthetic communication outage")

    client = bank_services.fed_client
    monkeypatch.setattr(bank_services, "fed_client", lambda bank: UnavailableFederation())
    assert not bank_services.WaveProducer("bank-a").step()["sent"]
    with db.session() as s:
        assert s.get(ReceiptIssued, receipt_id).send_status == "RevokePending"
    run_id = harness._run("bank-a", "gw-a-2.1", harness._permit("bank-a"))
    with db.session() as s:
        new_pkg = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == run_id))
    auditor = Principal("auditor", "Auditor", {"Bank.bank-a.Auditor"})
    operator = Principal("operator", "Operator", {"Bank.bank-a.Operator"})
    bank_services.review_package("bank-a", new_pkg.package_id, auditor, "Accepted", "new intact evidence")
    blocked = bank_services.issue_receipt("bank-a", new_pkg.package_id, operator)
    assert not blocked["sent"] and blocked["reasons"] == ["REVOCATION_PENDING"]
    monkeypatch.setattr(bank_services, "fed_client", client)
    assert bank_services.issue_receipt("bank-a", new_pkg.package_id, operator)["sent"]
    with db.session() as s:
        assert s.get(ReceiptIssued, receipt_id).send_status == "Revoked"


def test_export_gate(env, tmp_path):
    _ok(harness._ev_export(tmp_path / "ev"))


def test_readiness_approval_sod(env, tmp_path):
    _ok(harness._ev_approval(tmp_path / "ev"))


@pytest.fixture()
def approved_wave(env):
    from sqlalchemy import select

    from factory.auth import Principal
    from factory.bank_services import issue_receipt, review_package
    from factory.db import EvidencePackageRow
    from factory.runtime import bank_db
    from factory.web.fed_app import federation_service

    requester = Principal("requester", "Requester", {"Bank.bank-a.Operator", "Bank.bank-b.Operator", "Federation.PMO"})
    auditor = Principal("auditor", "Auditor", {"Bank.bank-a.Auditor", "Bank.bank-b.Auditor", "Federation.CAB"})
    second_cab = Principal("cab-2", "Second CAB member", {"Federation.CAB"})
    federation = federation_service()
    for bank, build in (("bank-a", "gw-a-2.1"), ("bank-b", "gw-b-1.4")):
        run_id = harness._run(bank, build, harness._permit(bank))
        with bank_db(bank).session() as session:
            package_id = session.scalar(select(EvidencePackageRow.package_id).where(EvidencePackageRow.run_id == run_id))
        review_package(bank, package_id, auditor, "Accepted", "verified synthetic evidence")
        issue_receipt(bank, package_id, requester)
    snapshot = federation.create_snapshot(requester)
    decision = federation.decide(auditor, snapshot.snapshot_id, snapshot.version, snapshot.digest, "Approve", "all ready")
    federation.decide(second_cab, snapshot.snapshot_id, snapshot.version, snapshot.digest, "Approve", "independent check")
    assert federation.control_info()["status"] == "Approved"
    return federation, snapshot.snapshot_id, decision.decision_id


def test_returned_evidence_is_resubmitted_from_a_new_run_without_rewriting_history(env):
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from factory.auth import Principal
    from factory.bank_services import issue_receipt, resubmit_evidence, review_package
    from factory.contracts import EvidenceVersionRequest
    from factory.db import EvidencePackageRow, ReviewRow
    from factory.runtime import artifact_store, bank_db
    from factory.web.bank_app import create_bank_app

    db, store = bank_db("bank-b"), artifact_store("bank-b")
    auditor = Principal("auditor", "Auditor", {"Bank.bank-b.Auditor"})
    operator = Principal("operator", "Operator", {"Bank.bank-b.Operator"})
    bad = harness._run("bank-b", "gw-b-1.3", harness._permit("bank-b"))
    fixed = harness._run("bank-b", "gw-b-1.4", harness._permit("bank-b"))
    with db.session() as s:
        old = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == bad))
        base = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == fixed))
    original = store.get("evidence", old.manifest_path)
    review_package("bank-b", old.package_id, auditor, "Rejected", "mandatory information loss")
    request = EvidenceVersionRequest(idempotency_key="revision", run_id=fixed, reasons="new build and independent tests")
    client = TestClient(create_bank_app("bank-b"))
    response = client.post(f"/evidence/{old.package_id}/resubmit", data=request.model_dump(), headers={"x-dev-user": "alice"}, follow_redirects=False)
    assert response.status_code == 303
    with db.session() as s:
        row = s.get(EvidencePackageRow, response.headers["location"].split("/")[-1])
    assert (row.version, row.supersedes, row.review_status) == (2, old.package_id, "Pending")
    assert resubmit_evidence("bank-b", old.package_id, operator, request).package_id == row.package_id
    with pytest.raises(ValueError, match="IdempotencyConflict"):
        resubmit_evidence("bank-b", old.package_id, operator, request.model_copy(update={"reasons": "different"}))
    with pytest.raises(ValueError, match="StaleVersion"):
        issue_receipt("bank-b", base.package_id, operator)
    review_package("bank-b", row.package_id, auditor, "Accepted", "new execution evidence reviewed")
    assert issue_receipt("bank-b", row.package_id, operator)["readiness"] == "Ready"
    assert store.get("evidence", old.manifest_path) == original
    with db.session() as s:
        assert s.scalar(select(ReviewRow.decision).where(ReviewRow.package_id == old.package_id)) == "Rejected"


def test_closure_requires_monitoring_and_keeps_readiness_unchanged(approved_wave):
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from factory.auth import Principal
    from factory.bank_services import WaveProducer, create_closure, issue_receipt, review_package, verify_registered_package
    from factory.config import get_settings
    from factory.contracts import EvidenceVersionRequest
    from factory.db import EvidencePackageRow, ReceiptIssued
    from factory.monitor.engine import MonitorEngine
    from factory.runtime import artifact_store, bank_db, fed_db
    from factory.web.bank_app import create_bank_app

    federation, _, _ = approved_wave
    db, store = bank_db("bank-a"), artifact_store("bank-a")
    operator = Principal("operator", "Operator", {"Bank.bank-a.Operator"})
    auditor = Principal("auditor", "Auditor", {"Bank.bank-a.Auditor"})
    with db.session() as s:
        pkg = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.kind == "readiness"))
        receipt_id = s.scalar(select(ReceiptIssued.receipt_id).where(ReceiptIssued.package_id == pkg.package_id))
    original = store.get("evidence", pkg.manifest_path)
    request = EvidenceVersionRequest(idempotency_key="before-monitoring", reasons="monitoring not yet observed")
    client = TestClient(create_bank_app("bank-a"))
    response = client.post(f"/evidence/{pkg.package_id}/closure", data=request.model_dump(exclude={"run_id"}), headers={"x-dev-user": "alice"}, follow_redirects=False)
    assert response.status_code == 303
    with db.session() as s:
        incomplete = s.get(EvidencePackageRow, response.headers["location"].split("/")[-1])
    assert incomplete.status == "Incomplete"
    review_package("bank-a", incomplete.package_id, auditor, "Rejected", "missing monitoring")
    with pytest.raises(PermissionError, match="ScopeDenied"):
        federation.evidence_control(receipt_id, "P-2C91")
    for bank in ("bank-a", "bank-b"):
        WaveProducer(bank).step()
    MonitorEngine(fed_db(), get_settings().kit_dir, ["P-7F3A", "P-2C91"]).tick()
    complete = create_closure("bank-a", pkg.package_id, operator, request.model_copy(update={"idempotency_key": "after-monitoring", "reasons": "synthetic monitoring observed"}))
    assert (complete.status, complete.kind, complete.version, complete.supersedes) == ("Sealed", "closure", 2, incomplete.package_id)
    assert verify_registered_package("bank-a", complete).ok
    review_package("bank-a", complete.package_id, auditor, "Accepted", "synthetic closure reviewed")
    with pytest.raises(ValueError, match="closure evidence"):
        issue_receipt("bank-a", complete.package_id, operator)
    assert store.get("evidence", pkg.manifest_path) == original


@pytest.mark.parametrize("entry_point", ["expire_snapshots", "control_info", "decisions", "snapshots"])
def test_expired_snapshot_invalidates_decision_and_wave(approved_wave, entry_point):
    from factory.canonical import utcnow
    from factory.db import DecisionRow, SnapshotRow, WaveRow

    federation, snapshot_id, decision_id = approved_wave
    with federation.db.session() as session:
        session.get(SnapshotRow, snapshot_id).expires_at = utcnow() - timedelta(seconds=1)
    getattr(federation, entry_point)()
    with federation.db.session() as session:
        snapshot = session.get(SnapshotRow, snapshot_id)
        decision = session.get(DecisionRow, decision_id)
        wave = session.get(WaveRow, snapshot.wave_id)
        assert snapshot.status == "Invalidated"
        assert decision.valid is False
        assert decision.invalidated_reason == "EXPIRED"
        assert wave.status == "Planning"


def test_expired_receipt_invalidates_an_approved_wave(approved_wave, monkeypatch):
    from factory.canonical import as_utc, utcnow
    from factory.db import DecisionRow, SnapshotRow
    from factory.federation import service

    federation, snapshot_id, decision_id = approved_wave
    with federation.db.session() as session:
        session.get(SnapshotRow, snapshot_id).expires_at = utcnow() + timedelta(days=30)
    receipt = federation.latest_receipt("P-7F3A")
    monkeypatch.setattr(service, "utcnow", lambda: as_utc(receipt.expires_at) + timedelta(seconds=1))
    assert federation.control_info()["status"] == "Planning"
    with federation.db.session() as session:
        assert session.get(DecisionRow, decision_id).valid is False
        assert session.get(SnapshotRow, snapshot_id).status_reason == "RECEIPT_EXPIRED"


@pytest.mark.parametrize(("initial_status", "expected_status"), [("Approved", "Planning"), ("InCutover", "Suspended"), ("Suspended", "Suspended")])
def test_monitor_cannot_start_an_expired_approval(approved_wave, initial_status, expected_status):
    from factory.canonical import utcnow
    from factory.config import get_settings
    from factory.db import DecisionRow, SnapshotRow, WaveRow
    from factory.monitor.engine import MonitorEngine

    federation, snapshot_id, decision_id = approved_wave
    with federation.db.session() as session:
        session.get(SnapshotRow, snapshot_id).expires_at = utcnow() - timedelta(seconds=1)
        session.get(WaveRow, "W-DEMO-01").status = initial_status
    MonitorEngine(federation.db, get_settings().kit_dir, ["P-7F3A", "P-2C91"]).tick()
    with federation.db.session() as session:
        assert session.get(WaveRow, "W-DEMO-01").status == expected_status
        assert session.get(DecisionRow, decision_id).valid is False


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"readiness": "Unknown", "reason_codes": ["EVIDENCE_INCOMPLETE"]}, "Unknown"),
        ({"readiness": "NotReady", "reason_codes": ["REVIEW_REJECTED"]}, "NotReady"),
        ({"mandatory_total": 0, "mandatory_executed": 0, "mandatory_passed": 0}, "Unknown"),
        ({"mandatory_passed": 199}, "Unknown"),
        ({"mandatory_executed": 201}, "Unknown"),
        ({"mandatory_failed": -1, "mandatory_passed": 201}, "Unknown"),
        ({"kit_version": "incompatible"}, "Unknown"),
    ],
)
def test_signed_receipt_cannot_promote_incomplete_or_inconsistent_results(approved_wave, changes, expected):
    from factory.auth import Principal
    from factory.canonical import new_id
    from factory.runtime import receipt_signer
    from factory.signing import sign_payload

    federation, _, _ = approved_wave
    current = federation.latest_receipt("P-7F3A")
    payload = {**current.payload, **changes, "receipt_id": new_id("rcpt")}
    envelope = sign_payload(payload, receipt_signer("bank-a"))
    federation.ingest_receipt(envelope, "P-7F3A", Principal("bank-a", "Bank-A", {"Ingest.bank-a"}, "app"))
    assert federation.participant_status({"participant_id": "P-7F3A", "display_name": "Bank-A"}).readiness.value == expected


def test_scope_and_roles(env, tmp_path):
    _ok(harness._ev_access_local(tmp_path / "ev"))


@pytest.mark.parametrize("expect_denied", [False, True])
@pytest.mark.parametrize("error", [TimeoutError("timed out"), ConnectionError("unreachable"), ValueError("bad probe")])
def test_access_probe_does_not_count_operational_errors_as_denials(error, expect_denied):
    from factory.ops import _attempt

    def fail():
        raise error

    result = _attempt("other bank", fail, expect_denied=expect_denied)
    assert result["actual"] == "inconclusive"
    assert result["ok"] is False


@pytest.mark.parametrize("status_code", [401, 403, 404, 422, 500])
def test_access_probe_requires_an_authorization_response(status_code):
    from factory.ops import _attempt

    def request():
        return httpx.Response(status_code, request=httpx.Request("GET", "https://example.test/rules")).raise_for_status()

    result = _attempt("other oracle", request, expect_denied=True)
    assert result["ok"] is (status_code in (401, 403))
    assert result["actual"] == ("denied" if status_code in (401, 403) else "inconclusive")


def test_access_probe_distinguishes_success_and_sql_denial():
    from factory.ops import _attempt

    assert _attempt("own resource", lambda: "ok", expect_denied=False)["ok"] is True
    assert _attempt("other resource", lambda: "ok", expect_denied=True)["ok"] is False

    def sql_denied():
        raise PermissionError("SQLSTATE 28000: SQL login rejected")

    assert _attempt("other SQL", sql_denied, expect_denied=True)["actual"] == "denied"
    assert _attempt("own SQL", sql_denied, expect_denied=False)["ok"] is False


def test_configuration_blocked(env, monkeypatch):
    import os

    from factory.config import reset_settings_cache
    from factory.orchestrator import check_configuration

    assert check_configuration("bank-a", None) == []
    os.environ["DEPLOYMENT_PROFILE_JSON"] = json.dumps(
        {
            "profile_id": "JP-x",
            "country": "JP",
            "storage_location": "japaneast",
            "inference_location": "eastus",
            "evaluation_location": "japaneast",
            "log_location": "japaneast",
            "recovery_location": "japaneast",
            "approved_services": [],
            "model_deployment_types": ["GlobalStandard"],
            "compliance_record_id": "x",
            "valid_until": "2020-01-01T00:00:00Z",
        }
    )
    reset_settings_cache()
    try:
        problems = check_configuration("bank-a", None)
        assert any("expired" in p for p in problems)
        assert any("inference_location" in p for p in problems)
        assert any("non-regional" in p for p in problems)
    finally:
        os.environ.pop("DEPLOYMENT_PROFILE_JSON")
        reset_settings_cache()


@pytest.mark.parametrize(
    ("scope", "types", "data", "problem"),
    [
        ("apac-datazone", ["Standard", "DataZoneStandard"], "synthetic-only", None),
        ("apac-datazone", ["Standard", "DataZoneStandard"], "restricted", "synthetic-only"),
        ("apac-datazone", ["GlobalStandard"], "synthetic-only", "non-regional"),
        ("in-country", ["DataZoneStandard"], "synthetic-only", "non-regional"),
        (None, ["DataZoneStandard"], None, "non-regional"),
    ],
)
def test_data_zone_inference_is_accepted_only_when_declared_and_synthetic(env, monkeypatch, scope, types, data, problem):
    from factory.config import reset_settings_cache
    from factory.orchestrator import check_configuration
    from factory.runtime import deployment_profile

    profile = deployment_profile().model_dump(mode="json")
    changes = {"model_deployment_types": types, "model_processing_scope": scope, "data_classification": data}
    profile = {k: v for k, v in (profile | changes).items() if v is not None}
    monkeypatch.setenv("DEPLOYMENT_PROFILE_JSON", json.dumps(profile))
    reset_settings_cache()
    try:
        problems = check_configuration("bank-a", None)
        assert problems == [] if problem is None else any(problem in p for p in problems)
    finally:
        monkeypatch.undo()
        reset_settings_cache()


def test_blocked_configuration_fails_run_without_ai(env):
    import os

    from factory.config import reset_settings_cache
    from factory.db import Run
    from factory.runtime import bank_db

    os.environ["DEPLOYMENT_PROFILE_JSON"] = json.dumps(
        {
            "profile_id": "JP-x",
            "country": "SG",
            "storage_location": "japaneast",
            "inference_location": "japaneast",
            "evaluation_location": "japaneast",
            "log_location": "japaneast",
            "recovery_location": "japaneast",
            "approved_services": [],
            "model_deployment_types": ["Standard"],
            "compliance_record_id": "x",
            "valid_until": "2030-01-01T00:00:00Z",
        }
    )
    reset_settings_cache()
    try:
        calls = []
        rid = harness._run("bank-a", "gw-a-2.1", None, mode="agent", client_factory=lambda m: calls.append(m))
        with bank_db("bank-a").session() as s:
            r = s.get(Run, rid)
            assert r.status == "Failed" and r.reason == "BlockedConfiguration"
        assert calls == []
    finally:
        os.environ.pop("DEPLOYMENT_PROFILE_JSON")
        reset_settings_cache()


def test_idempotency(env):
    from factory.contracts import RunRequest
    from factory.orchestrator import IdempotencyConflict, create_run
    from factory.runtime import bank_db

    db = bank_db("bank-a")
    r1, c1 = create_run(db, "bank-a", RunRequest(ai_mode="baseline", idempotency_key="k1"), "u", "u")
    r2, c2 = create_run(db, "bank-a", RunRequest(ai_mode="baseline", idempotency_key="k1"), "u", "u")
    assert c1 and not c2 and r1.run_id == r2.run_id
    try:
        create_run(db, "bank-a", RunRequest(ai_mode="agent", idempotency_key="k1"), "u", "u")
        raise AssertionError("conflict expected")
    except IdempotencyConflict:
        pass


@pytest.mark.parametrize(("run_type", "stage"), [("drill-only", "a3_drill"), ("understanding-only", "a1_understanding")])
def test_scoped_run_never_produces_readiness(env, run_type, stage):
    from sqlalchemy import select

    from factory.contracts import RunRequest
    from factory.db import EvidencePackageRow, Run, Step
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import bank_db

    database = bank_db("bank-a")
    run, _ = create_run(database, "bank-a", RunRequest(run_type=run_type, ai_mode="baseline", idempotency_key="scoped"), "requester", "Requester")
    worker = Orchestrator("bank-a")
    if run_type == "drill-only":
        assert worker.process(run.run_id).value == "WaitingForHuman"
        permit = harness._permit("bank-a")
        with database.session() as session:
            assert session.get(Step, (run.run_id, stage)) is None
            session.get(Run, run.run_id).permit_id = permit
    assert worker.process(run.run_id).value == "Completed"
    with database.session() as session:
        assert set(session.scalars(select(Step.step).where(Step.run_id == run.run_id))) == {"preflight", stage, "finalize"}
        assert session.get(Run, run.run_id).qualification == "Incomplete"
        assert session.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == run.run_id)) is None


def test_committed_preflight_refusal_survives_restart(env, monkeypatch):
    from factory import orchestrator
    from factory.config import get_settings
    from factory.contracts import RunRequest
    from factory.db import Run, Step
    from factory.runtime import bank_db

    database = bank_db("bank-a")
    run, _ = orchestrator.create_run(database, "bank-a", RunRequest(ai_mode="baseline", idempotency_key="blocked"), "requester", "Requester")
    monkeypatch.setattr(orchestrator, "check_configuration", lambda *args, **kwargs: ["unapproved location"])
    settings = get_settings()
    settings.fault_inject = "after_commit:preflight"
    with pytest.raises(orchestrator.InjectedStop):
        orchestrator.Orchestrator("bank-a").process(run.run_id)
    settings.fault_inject = None
    assert orchestrator.Orchestrator("bank-a").process(run.run_id).value == "Failed"
    with database.session() as session:
        assert session.get(Run, run.run_id).reason == "BlockedConfiguration"
        assert session.get(Step, (run.run_id, "a1_understanding")) is None


def test_waiting_for_permit_then_resume(env):
    from factory.db import Run
    from factory.orchestrator import Orchestrator
    from factory.runtime import bank_db

    rid = harness._run("bank-a", "gw-a-2.1", None)
    with bank_db("bank-a").session() as s:
        r = s.get(Run, rid)
        assert r.status == "WaitingForHuman" and r.reason == "PermitRequired"
        r.permit_id = harness._permit("bank-a")
    assert harness.complete_synthetic_run(Orchestrator("bank-a"), rid).value == "Completed"


@pytest.mark.parametrize("call_limit", [2, 30])
def test_agent_budget_is_per_run_and_includes_evidence_drafting(env, harness_root, call_limit):
    from factory.db import Run, Step
    from factory.harness.models import ScriptedModel
    from factory.runtime import bank_db

    profile_path = harness_root / "harness/profiles/default.json"
    profile = json.loads(profile_path.read_text())
    profile["limits"]["max_llm_calls"] = call_limit
    profile_path.write_text(json.dumps(profile))
    calls = []

    def client_factory(model):
        return ScriptedModel(lambda messages: calls.append(model) or "{}")

    run_id = harness._run("bank-a", "gw-a-2.1", harness._permit("bank-a"), mode="agent", client_factory=client_factory)
    with bank_db("bank-a").session() as session:
        run = session.get(Run, run_id)
        assert len(calls) <= call_limit
        assert run.usage["llm_calls"] == len(calls)
        assert run.usage["input_tokens"] == 400 * len(calls)
        assert "budget" in session.get(Step, (run_id, "a5_evidence")).summary


def test_run_budget_survives_interruption_before_step_commit(env, monkeypatch, harness_root):
    from factory.config import reset_settings_cache
    from factory.contracts import RunRequest
    from factory.harness.models import ScriptedModel
    from factory.orchestrator import InjectedStop, Orchestrator, create_run
    from factory.runtime import bank_db

    profile_path = harness_root / "harness/profiles/default.json"
    profile = json.loads(profile_path.read_text())
    profile["limits"]["max_llm_calls"] = 2
    profile_path.write_text(json.dumps(profile))
    monkeypatch.setenv("FAULT_INJECT", "before_commit:a1_understanding")
    reset_settings_cache()
    calls = []

    def client_factory(model):
        return ScriptedModel(lambda messages: calls.append(model) or "{}")

    request = RunRequest(gateway_build="gw-a-2.1", ai_mode="agent", permit_id=harness._permit("bank-a"), idempotency_key="budget-resume")
    run, _ = create_run(bank_db("bank-a"), "bank-a", request, "requester", "Requester")
    with pytest.raises(InjectedStop):
        harness.complete_synthetic_run(Orchestrator("bank-a", client_factory=client_factory), run.run_id)
    assert len(calls) == 1
    profile["limits"]["max_llm_calls"] = 100
    profile_path.write_text(json.dumps(profile))
    monkeypatch.delenv("FAULT_INJECT")
    reset_settings_cache()
    harness.complete_synthetic_run(Orchestrator("bank-a", client_factory=client_factory), run.run_id)
    assert len(calls) == 2


def test_run_profile_is_frozen_and_idempotency_does_not_rebind_it(env, harness_root):
    from factory.contracts import RunRequest
    from factory.orchestrator import create_run
    from factory.runtime import bank_db

    database = bank_db("bank-a")
    request = RunRequest(ai_mode="baseline", idempotency_key="pinned-profile")
    original, _ = create_run(database, "bank-a", request, "requester", "Requester")
    (harness_root / "harness/profiles/bank-a.json").write_text(json.dumps({"profile_id": "updated-company", "model": "gpt-4o", "limits": {"max_llm_calls": 1}}))
    duplicate, created = create_run(database, "bank-a", request, "requester", "Requester")
    fresh, _ = create_run(database, "bank-a", request.model_copy(update={"idempotency_key": "new-profile"}), "requester", "Requester")
    assert not created and duplicate.run_id == original.run_id
    assert duplicate.harness_sha256 == original.harness_sha256
    assert fresh.harness_sha256 != original.harness_sha256
    assert original.harness_snapshot["limits"]["max_llm_calls"] == 30
    assert fresh.harness_snapshot["limits"]["max_llm_calls"] == 1


def test_legacy_or_corrupted_snapshot_blocks_before_any_step_execution(env):
    from factory.contracts import RunRequest
    from factory.db import Run, Step
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import bank_db

    database = bank_db("bank-a")
    for case in ("missing", "corrupt"):
        run, _ = create_run(database, "bank-a", RunRequest(ai_mode="baseline", idempotency_key=case), "requester", "Requester")
        with database.session() as session:
            stored = session.get(Run, run.run_id)
            stored.harness_sha256 = None if case == "missing" else "0" * 64
        assert Orchestrator("bank-a").process(run.run_id).value == "Failed"
        with database.session() as session:
            stored = session.get(Run, run.run_id)
            assert stored.qualification == "Incomplete" and stored.reason == "BlockedConfiguration"
            assert session.get(Step, (run.run_id, "preflight")) is None


def test_ai_mode_without_endpoint_is_not_silently_a_baseline(env, monkeypatch):
    from factory.config import reset_settings_cache
    from factory.contracts import RunRequest
    from factory.db import Run, Step
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import bank_db

    monkeypatch.delenv("AOAI_ENDPOINT", raising=False)
    reset_settings_cache()
    database = bank_db("bank-a")
    run, _ = create_run(database, "bank-a", RunRequest(ai_mode="agent", idempotency_key="no-endpoint"), "requester", "Requester")
    assert Orchestrator("bank-a").process(run.run_id).value == "Failed"
    with database.session() as session:
        assert session.get(Run, run.run_id).qualification == "Incomplete"
        assert session.get(Step, (run.run_id, "a1_understanding")) is None


def test_harness_schema_upgrade_preserves_legacy_rows(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from factory.db import BankBase, Database

    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE runs (run_id VARCHAR(64) PRIMARY KEY, prompt_version VARCHAR(32))")
        connection.exec_driver_sql("INSERT INTO runs VALUES ('legacy', 'old')")
    database = Database(url, BankBase)
    database.create_all()
    database.create_all()
    assert {"harness_sha256", "harness_snapshot"} <= {c["name"] for c in inspect(engine).get_columns("runs")}
    with engine.connect() as connection:
        assert tuple(connection.execute(text("SELECT run_id, prompt_version, harness_sha256, harness_snapshot FROM runs")).one()) == ("legacy", "old", None, None)
    database.engine.dispose()
    engine.dispose()


def test_illegal_transitions_refused(env):
    from factory.contracts import RunStatus
    from factory.orchestrator import transition
    from factory.runtime import bank_db

    rid = harness._run("bank-a", "gw-a-2.1", harness._permit("bank-a"))
    assert not transition(bank_db("bank-a"), rid, RunStatus.RUNNING)  # Completed is terminal
    assert not transition(bank_db("bank-a"), rid, RunStatus.CANCELLED)


def test_status_literals_fit_sql_server_columns():
    """SQLite ignores VARCHAR lengths; SQL Server does not. Every literal status written must fit its column."""
    import ast
    from pathlib import Path

    from factory import db

    widths = {}
    for base in (db.BankBase, db.FedBase):
        for table in base.metadata.tables.values():
            for col in table.columns:
                if getattr(col.type, "length", None):
                    widths.setdefault(col.name, set()).add(col.type.length)
    src = Path(db.__file__).parent
    problems = []
    for f in src.rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                for t in node.targets:
                    if isinstance(t, ast.Attribute) and t.attr in widths and len(node.value.value) > min(widths[t.attr]):
                        problems.append(f"{f.name}:{node.lineno} {t.attr}={node.value.value!r}")
    assert not problems, problems


def test_telemetry_keeps_requests_and_factory_spans_but_not_library_internals():
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from factory.obs import _DropLibrarySpans

    exporter, provider = InMemorySpanExporter(), TracerProvider()
    provider.add_span_processor(_DropLibrarySpans())  # type: ignore[arg-type]
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    asgi, http = provider.get_tracer("opentelemetry.instrumentation.asgi"), provider.get_tracer("opentelemetry.instrumentation.httpx")
    with asgi.start_as_current_span("GET /api/runs", kind=trace.SpanKind.SERVER):
        with provider.get_tracer("factory").start_as_current_span("run step"):
            pass
        with asgi.start_as_current_span("http send"):
            pass
        for scope in ("azure.core.tracing.ext.opentelemetry_span", "azure-storage-blob"):
            with provider.get_tracer(scope).start_as_current_span("download_blob"), http.start_as_current_span("nested", kind=trace.SpanKind.CLIENT):
                pass
        with http.start_as_current_span("POST federation", kind=trace.SpanKind.CLIENT):
            pass
    assert {span.name for span in exporter.get_finished_spans()} == {"GET /api/runs", "run step", "POST federation"}
