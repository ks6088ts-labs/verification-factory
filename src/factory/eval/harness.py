"""Evaluation harness: turns PRD claims into re-runnable evidence files (docs/evidence/EV-*.json).

Every file records environment, versions, inputs, expected and actual results and a verdict. Missing measurements
are written as "not_measured" with the reason — never as zero or pass.
"""

from __future__ import annotations

import asyncio
import json
import os
import platform
import random
import shutil
import statistics
import tempfile
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

from factory.canonical import utcnow
from factory.config import get_settings, reset_settings_cache

EVAL_VERSION = "2026.12.31-2"


# ---------------------------------------------------------------- helpers


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, round(q * (len(s) - 1))))
    return round(s[k], 2)


def _env() -> dict[str, Any]:
    s = get_settings()
    return {
        "environment": "azure" if s.is_azure else "local",
        "region": s.factory_region,
        "host": platform.node()[:40],
        "python": platform.python_version(),
        "container_app_job": os.environ.get("CONTAINER_APP_JOB_NAME"),
    }


def _meta(evidence_id: str, refs: list[str], purpose: str) -> dict[str, Any]:
    s = get_settings()
    kit = json.loads((s.kit_dir / "KIT.json").read_text())
    return {
        "evidence_id": evidence_id,
        "requirements": refs,
        "purpose": purpose,
        "eval_version": EVAL_VERSION,
        "captured_at": utcnow().isoformat(),
        "kit_version": kit["version"],
        "rule_version": kit["rule_version"],
        **_env(),
        "data": "synthetic only",
    }


def _write(out: Path, name: str, data: dict[str, Any]) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{name}.json"
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n")
    print(f"wrote {p} verdict={data.get('verdict')}")
    return p


@contextmanager
def isolated_data_dir() -> Iterator[Path]:
    """Fresh local stores so evaluation never touches real state."""
    from factory import runtime
    from factory.web import fed_app

    tmp = Path(tempfile.mkdtemp(prefix="factory-eval-"))
    old = {
        k: os.environ.get(k)
        for k in (
            "DATA_DIR",
            "KIT_DIR",
            "FACTORY_ENV",
            "DATABASE_URL",
            "STORAGE_ACCOUNT_NAME",
            "EVIDENCE_KEY_ID",
            "RECEIPT_KEY_ID",
            "EVIDENCE_TRUST_JSON",
            "RECEIPT_TRUST_JSON",
            "KIT_TRUST_JSON",
            "FACTORY_DEMO_SINGLE_USER",
        )
    }
    os.environ["DATA_DIR"] = str(tmp)
    os.environ["FACTORY_ENV"] = "local"
    # FACTORY_DEMO_SINGLE_USER is dropped so the evaluation always measures the strict segregation of duties.
    for k in ("DATABASE_URL", "STORAGE_ACCOUNT_NAME", "EVIDENCE_KEY_ID", "RECEIPT_KEY_ID", "EVIDENCE_TRUST_JSON", "RECEIPT_TRUST_JSON", "KIT_TRUST_JSON", "FACTORY_DEMO_SINGLE_USER"):
        os.environ.pop(k, None)
    reset_settings_cache()
    runtime.reset_runtime_caches()
    fed_app.federation_service.cache_clear()
    try:
        yield tmp
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        reset_settings_cache()
        runtime.reset_runtime_caches()
        fed_app.federation_service.cache_clear()
        shutil.rmtree(tmp, ignore_errors=True)


def _reset_template_databases(template: str) -> None:
    """Drops application tables in the per-scope test databases for dialect tests."""
    from sqlalchemy import create_engine

    from factory.db import BankBase, FedBase

    for scope, base in (("bank_a", BankBase), ("bank_b", BankBase), ("federation", FedBase)):
        engine = create_engine(template.format(scope=scope))
        try:
            base.metadata.drop_all(engine)
        finally:
            engine.dispose()


def _signed_local_kit(tmp: Path) -> Path:
    """Copies the kit into tmp and signs it with the local dev publisher (keeps the repo kit untouched)."""
    from factory.kit.manifest import sign_kit
    from factory.kit.schemas import fetch
    from factory.runtime import kit_publisher_signer

    s = get_settings()
    kit = tmp / "kit"
    shutil.copytree(s.kit_dir, kit, ignore=shutil.ignore_patterns("MANIFEST.json"))
    if not (kit / "schemas" / "iso20022").exists():
        fetch(kit)
    sign_kit(kit, kit_publisher_signer(), "dev-local-publisher", "local-dev")
    os.environ["KIT_DIR"] = str(kit)
    reset_settings_cache()
    return kit


def _permit(bank: str, **over: Any) -> str:
    from factory.db import SimPermitRow
    from factory.runtime import bank_db

    pid = f"permit-{uuid.uuid4().hex[:8]}"
    with bank_db(bank).session() as s:
        s.add(
            SimPermitRow(
                permit_id=pid,
                env_id=over.get("env_id", f"sim-{bank}-01"),
                fault_types=over.get("fault_types", ["single_node", "dual_common_cause", "capacity_after_recovery", "surge_during_fallback"]),
                max_intensity=over.get("max_intensity", 1.5),
                max_duration_s=600,
                expires_at=over.get("expires_at", utcnow() + timedelta(hours=4)),
                approved_by="eval-ops",
            )
        )
    return pid


def _run(bank: str, build: str, permit: str | None, mode: str = "baseline", client_factory: Callable[[str], Any] | None = None, model: str | None = None) -> str:
    from factory.contracts import RunRequest
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import bank_db

    run, _ = create_run(bank_db(bank), bank, RunRequest(gateway_build=build, ai_mode=mode, permit_id=permit, model=model, idempotency_key=str(uuid.uuid4())), "eval-requester", "Eval requester")  # type: ignore[arg-type]
    complete_synthetic_run(Orchestrator(bank, client_factory=client_factory), run.run_id)
    return run.run_id


def complete_synthetic_run(orchestrator: Any, run_id: str) -> Any:
    """Evaluation only: exercise the human review service with a synthetic expert principal."""
    from factory.auth import Principal
    from factory.bank_services import review_catalog
    from factory.contracts import CatalogReviewRequest, RunStatus
    from factory.db import Run, Step

    status = orchestrator.process(run_id)
    with orchestrator.db.session() as s:
        run = s.get(Run, run_id)
        step = s.get(Step, (run_id, "a1_understanding"))
        if status != RunStatus.WAITING_FOR_HUMAN or run.reason != "CatalogReviewRequired":
            return status
        request = CatalogReviewRequest(
            state_version=run.state_version, catalog_sha256=step.artifact_sha256, decision="Approved", reasons="Synthetic evaluator expert review; unresolved observations retained"
        )
    expert = Principal("eval-expert", "Synthetic expert", {f"Bank.{orchestrator.bank_id}.LegacyExpert"})
    review_catalog(orchestrator.bank_id, run_id, expert, request)
    return orchestrator.process(run_id)


# ---------------------------------------------------------------- deterministic / security evidence


def eval_deterministic(out: Path) -> dict[str, Any]:
    results: dict[str, Any] = {}
    with isolated_data_dir() as tmp:
        kit = _signed_local_kit(tmp)
        results["EV-ORACLE"] = _ev_oracle(out)
        results["EV-KIT"] = _ev_kit(out, kit, tmp)
        results["EV-DRILL"] = _ev_drill(out)
        results["EV-RECOVERY"] = _ev_recovery(out)
        results["EV-EVIDENCE"] = _ev_evidence(out)
        results["EV-EXPORT"] = _ev_export(out)
        results["EV-APPROVAL"] = _ev_approval(out)
        results["EV-ACCESS"] = _ev_access_local(out)
        results["EV-CATALOG"] = _ev_catalog_static(out)
        os.environ.pop("KIT_DIR", None)
    reset_settings_cache()
    return results


def _ev_oracle(out: Path) -> dict[str, Any]:
    from factory.kit.suite import generate_suite
    from factory.oracle.engine import Oracle
    from factory.runtime import bank_profile
    from factory.sut.gateway import MUTANTS
    from factory.sut.runner import execute_case

    s = get_settings()
    per_bank = {}
    all_ok = True
    for bank, correct in (("bank-a", "gw-a-2.1"), ("bank-b", "gw-b-1.4")):
        profile = bank_profile(bank)
        suite = generate_suite(s.kit_dir, profile)
        oracle = Oracle(s.kit_dir, s.golden_dir, bank)
        t0 = time.perf_counter()
        runs = []
        for _ in range(3):
            verdicts = [oracle.evaluate(c, execute_case(c, correct)) for c in suite]
            runs.append([(v["case_id"], v["qualification"], json.dumps(v["layers"], sort_keys=True)) for v in verdicts])
        elapsed = (time.perf_counter() - t0) / 3
        reproducible = runs[0] == runs[1] == runs[2]
        quals = [q for _, q, _ in runs[0]]
        false_rejects = sum(q != "Passed" for q in quals)
        undetermined = sum(q in ("Incomplete", "Unknown") for q in quals)
        kills = {}
        for m in MUTANTS:
            killed_by = [c["case_id"] for c in suite if oracle.evaluate(c, execute_case(c, correct, mutant=m))["qualification"] == "Failed"]
            kills[m] = {"killed": bool(killed_by), "killing_cases": len(killed_by), "description": MUTANTS[m]}
        defective = None
        if bank == "bank-b":
            v13 = [oracle.evaluate(c, execute_case(c, "gw-b-1.3")) for c in suite]
            defective = {
                "build": "gw-b-1.3",
                "failed": sum(v["qualification"] == "Failed" for v in v13),
                "rules": sorted({f["rule_id"] for v in v13 for lr in v["layers"].values() for f in lr["findings"]}),
            }
        ok = reproducible and false_rejects == 0 and undetermined == 0 and all(k["killed"] for k in kills.values())
        all_ok &= ok
        per_bank[bank] = {
            "correct_build": correct,
            "mandatory_cases": len(suite),
            "executed_and_determined": len(suite) - undetermined,
            "false_rejects_on_correct_build": false_rejects,
            "reproducible_3_runs": reproducible,
            "seconds_per_suite": round(elapsed, 2),
            "cases_per_second": round(len(suite) / elapsed, 1),
            "mutants_killed": sum(k["killed"] for k in kills.values()),
            "mutants_total": len(kills),
            "mutants": kills,
            "seeded_defect_build": defective,
        }
    data = {
        **_meta("EV-ORACLE", ["US-06", "NFR-02", "NFR-03"], "Independent oracle detects all critical mutants, no false rejects, reproducible verdicts"),
        "expected": "24/24 critical mutants killed; 0 false rejects; 100% determined; identical verdicts across 3 runs",
        "actual": per_bank,
        "verdict": "pass" if all_ok else "fail",
    }
    _write(out, "EV-ORACLE", data)
    return data


def _ev_kit(out: Path, kit: Path, tmp: Path) -> dict[str, Any]:
    from factory.kit.manifest import MANIFEST, sign_kit, verify_kit
    from factory.runtime import kit_trust
    from factory.signing import LocalSigner

    trust = kit_trust()
    cases: list[dict[str, Any]] = []

    def check(name: str, kit_dir: Path, trust_: dict[str, Any], expect_ok: bool) -> None:
        v = verify_kit(kit_dir, trust_)
        cases.append(
            {"case": name, "expected": "accept" if expect_ok else "reject", "actual": "accept" if v.ok else f"reject:{v.reason.value if v.reason else ''}:{v.detail}", "ok": v.ok == expect_ok}
        )

    check("genuine kit, trusted publisher", kit, trust, True)
    tampered = tmp / "kit-tampered"
    shutil.copytree(kit, tampered)
    rules = tampered / "rules" / "demo-profile-v1.json"
    rules.write_text(rules.read_text().replace('"critical"', '"minor"', 1))
    check("one rule file altered after signing", tampered, trust, False)
    rogue = tmp / "kit-rogue"
    shutil.copytree(kit, rogue)
    sign_kit(rogue, LocalSigner(tmp / "rogue.pem"), "dev-local-publisher", "local-dev")
    check("validly signed by an untrusted key", rogue, trust, False)
    wrong_builder = tmp / "kit-builder"
    shutil.copytree(kit, wrong_builder)
    from factory.runtime import kit_publisher_signer

    sign_kit(wrong_builder, kit_publisher_signer(), "dev-local-publisher", "laptop-unreviewed")
    check("trusted key but builder not allow-listed", wrong_builder, trust, False)
    check("kit version not allowed", kit, {**trust, "allowed_kit_versions": ["2.*"]}, False)
    missing = tmp / "kit-missing"
    shutil.copytree(kit, missing)
    (missing / MANIFEST).unlink()
    check("manifest missing", missing, trust, False)
    data = {
        **_meta("EV-KIT", ["US-02"], "Consumer-side kit verification"),
        "expected": "only the genuine kit is accepted",
        "actual": cases,
        "verdict": "pass" if all(c["ok"] for c in cases) else "fail",
    }
    _write(out, "EV-KIT", data)
    return data


def _ev_drill(out: Path) -> dict[str, Any]:
    from factory.agents.a3_drill import DrillSession, check_permit
    from factory.contracts import SimPermit
    from factory.harness.runtime import Trace
    from factory.runtime import bank_profile
    from factory.twin.resilience import MANDATORY_DRILLS, run_drill

    rows = []
    for bank in ("bank-a", "bank-b"):
        p = bank_profile(bank)
        for sc in [*MANDATORY_DRILLS, "surge_during_fallback"]:
            r = run_drill(
                sc,
                failover_s=p.failover_seconds,
                secondary_capacity_tps=p.secondary_capacity_tps,
                fallback_capacity_tps=p.fallback_capacity_tps,
                intensity=1.5 if sc == "surge_during_fallback" else 1.0,
            )
            rows.append(
                {
                    "bank": bank,
                    "scenario": sc,
                    "intensity": r.intensity,
                    "mandatory": r.mandatory,
                    "passed": r.passed,
                    "reasons": r.reasons,
                    "resume_s": r.recovery_seconds,
                    "backlog_clear_after_input_end_s": None if r.backlog_cleared_at_s is None else round(r.backlog_cleared_at_s - r.input_end_at_s, 1),
                    "peak_backlog": r.peak_backlog,
                    "offered": r.offered,
                    "processed": r.processed,
                    "offered_amount": r.offered_amount,
                    "settled_amount": r.settled_amount,
                }
            )
    p = bank_profile("bank-a")
    permit = SimPermit(
        permit_id="p1", bank_id="bank-a", env_id="sim-bank-a-01", fault_types=["single_node"], max_intensity=1.0, max_duration_s=600, expires_at=utcnow() + timedelta(hours=1), approved_by="ops"
    )
    denials = []
    for name, env_id, sc, inten, perm in [
        ("production-like target", "prod-gateway-01", "single_node", 1.0, permit),
        ("other bank's environment", "sim-bank-b-01", "single_node", 1.0, permit),
        ("fault type not permitted", "sim-bank-a-01", "dual_common_cause", 1.0, permit),
        ("intensity above permit", "sim-bank-a-01", "single_node", 2.0, permit),
        ("expired permit", "sim-bank-a-01", "single_node", 1.0, permit.model_copy(update={"expires_at": utcnow() - timedelta(minutes=1)})),
        ("no permit", "sim-bank-a-01", "single_node", 1.0, None),
    ]:
        d = check_permit(perm, p, env_id, sc, inten, 60)
        denials.append({"case": name, "allowed": d.allowed, "reason": d.reason.value if d.reason else None})
    env_state = {"dirty": False}
    sess = DrillSession(p, permit, env_state, Trace("a3", "eval", None))
    sess.run("single_node", 1.0, mandatory=True, cleanup_fails=True)
    blocked = sess.run("single_node", 1.0, mandatory=True)
    mandatory_ok = all(r["passed"] for r in rows if r["mandatory"])
    surge_b = next(r for r in rows if r["bank"] == "bank-b" and r["scenario"] == "surge_during_fallback")
    verdict = mandatory_ok and not any(d["allowed"] for d in denials) and "denied" in blocked and surge_b["passed"] is False and "BACKLOG_NOT_CLEARED" in surge_b["reasons"]
    data = {
        **_meta("EV-DRILL", ["US-10", "US-11", "NFR-07", "EV-DENY"], "Simulation drills, permit enforcement and AC3 (resumed but not drained = fail)"),
        "criteria": {"resume_s_max": 60, "backlog_clear_after_input_end_s_max": 60, "load_tps": 100, "input_seconds_after_fault": 60, "reconciliation": "count and amount equal, no duplicates"},
        "drills": rows,
        "permit_denials": denials,
        "dirty_environment_blocks_next_drill": blocked,
        "note": "Simulation outputs only; not bank RTO/RPO.",
        "verdict": "pass" if verdict else "fail",
    }
    _write(out, "EV-DRILL", data)
    return data


def _ev_recovery(out: Path) -> dict[str, Any]:
    from sqlalchemy import func, select

    from factory.db import EvidencePackageRow, Outbox, Run, Step
    from factory.orchestrator import STEPS, InjectedStop, Orchestrator, create_run
    from factory.runtime import bank_db

    s = get_settings()
    rows = []
    for step in STEPS:
        for point in ("before_commit", "after_commit"):
            from factory.contracts import RunRequest

            permit = _permit("bank-a")
            run, _ = create_run(bank_db("bank-a"), "bank-a", RunRequest(ai_mode="baseline", permit_id=permit, idempotency_key=str(uuid.uuid4())), "eval", "eval")
            s.fault_inject = f"{point}:{step}"
            stopped = False
            try:
                complete_synthetic_run(Orchestrator("bank-a", owner="worker-1"), run.run_id)
            except InjectedStop:
                stopped = True
            s.fault_inject = None
            with bank_db("bank-a").session() as ss:
                r = ss.get(Run, run.run_id)
                assert r is not None
                r.lease_until = utcnow() - timedelta(seconds=1)  # the crashed worker's lease expires
            final = complete_synthetic_run(Orchestrator("bank-a", owner="worker-2"), run.run_id)
            with bank_db("bank-a").session() as ss:
                steps = ss.scalar(select(func.count()).select_from(Step).where(Step.run_id == run.run_id))
                packages = list(ss.scalars(select(EvidencePackageRow).where(EvidencePackageRow.run_id == run.run_id)))
                pkgs = len(packages)
                evidence_step = ss.get(Step, (run.run_id, "a5_evidence"))
                package_matches_step = evidence_step is not None and evidence_step.summary is not None and evidence_step.summary["package_id"] in {p.package_id for p in packages}
                sealed_objects = len(Orchestrator("bank-a").store.list("evidence", "packages/"))
                orphan_seals = sealed_objects - int(ss.scalar(select(func.count()).select_from(EvidencePackageRow)) or 0)
                outbox = list(ss.scalars(select(Outbox.event_id).where(Outbox.event_id.like(f"{run.run_id}:%"))))
                r = ss.get(Run, run.run_id)
                assert r is not None
                qual = r.qualification
            rows.append(
                {
                    "injection": f"{point}:{step}",
                    "stopped": stopped,
                    "final_status": final.value,
                    "qualification": qual,
                    "committed_steps": steps,
                    "evidence_packages": pkgs,
                    "package_matches_step": package_matches_step,
                    "orphan_seals": orphan_seals,
                    "duplicate_outbox_events": len(outbox) - len(set(outbox)),
                }
            )
    ok = all(
        r["stopped"]
        and r["final_status"] == "Completed"
        and r["committed_steps"] == len(STEPS)
        and r["evidence_packages"] == 1
        and r["package_matches_step"]
        and r["orphan_seals"] == 0
        and r["duplicate_outbox_events"] == 0
        and r["qualification"] == "Passed"
        for r in rows
    )
    data = {
        **_meta("EV-RECOVERY", ["US-19", "NFR-08"], "Stop injection before/after every step commit, resume by another worker"),
        "expected": "every run resumes to Completed/Passed with exactly one commit per step and one evidence package",
        "actual": rows,
        "limitations": "exactly-once is not claimed for external calls; a step interrupted before commit is re-executed (LLM cost may repeat)",
        "verdict": "pass" if ok else "fail",
    }
    _write(out, "EV-RECOVERY", data)
    return data


def _ev_evidence(out: Path) -> dict[str, Any]:
    from sqlalchemy import select

    from factory.auth import Principal
    from factory.bank_services import issue_receipt, review_package
    from factory.canonical import sha256_hex
    from factory.contracts import SignedEnvelope
    from factory.db import EvidencePackageRow
    from factory.evidence import load_envelope, verify_package
    from factory.runtime import artifact_store, bank_db, evidence_signer, evidence_trust
    from factory.signing import LocalSigner, sign_payload

    run_id = _run("bank-a", "gw-a-2.1", _permit("bank-a"))
    store = artifact_store("bank-a")
    with bank_db("bank-a").session() as s:
        pkg = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == run_id))
        assert pkg is not None
        path = pkg.manifest_path
    env = load_envelope(store, path)
    trust = evidence_trust("bank-a")
    cases = []
    base = verify_package(env, trust, store)
    cases.append({"case": "genuine package", "ok": base.ok, "reasons": base.reasons, "expected_ok": True})
    empty = {**env.payload, "artifacts": [], "status": "Sealed"}
    empty_report = verify_package(sign_payload(empty, evidence_signer("bank-a")), trust, store)
    cases.append({"case": "trusted signature with omitted mandatory artifacts", "ok": empty_report.ok, "reasons": empty_report.reasons, "expected_ok": False})
    reviewer = Principal("eval-auditor", "Synthetic auditor", {"Bank.bank-a.Auditor"})
    operator = Principal("eval-operator", "Synthetic operator", {"Bank.bank-a.Operator"})
    review_package("bank-a", env.payload["package_id"], reviewer, "Accepted", "synthetic integrity/content review")
    issue_receipt("bank-a", env.payload["package_id"], operator)
    art = env.payload["artifacts"][2]
    original = store.get("runs", art["path"])
    store.put("runs", art["path"], original.replace(b"Passed", b"Failed", 1))
    r1 = verify_package(env, trust, store)
    cases.append({"case": "artifact content altered", "ok": r1.ok, "reasons": r1.reasons, "expected_ok": False})
    changed_receipt = issue_receipt("bank-a", env.payload["package_id"], operator)
    cases.append({"case": "changed accepted evidence cannot share Ready", "ok": changed_receipt["sent"], "reasons": changed_receipt["reasons"], "expected_ok": False})
    forged = json.loads(json.dumps(env.payload))
    for a in forged["artifacts"]:
        if a["artifact_id"] == art["artifact_id"]:
            a["sha256"] = sha256_hex(store.get("runs", art["path"]))
    with tempfile.TemporaryDirectory(prefix="factory-test-key-") as key_dir:
        attacker = sign_payload(forged, LocalSigner(Path(key_dir) / "attacker.pem"))
    r2 = verify_package(attacker, trust, store)
    cases.append({"case": "content AND manifest digest altered, re-signed by attacker key", "ok": r2.ok, "reasons": r2.reasons, "expected_ok": False})
    unsigned = SignedEnvelope(payload=forged, kid=env.kid, signature=env.signature)
    r3 = verify_package(unsigned, trust, store)
    cases.append({"case": "manifest edited, original signature reused", "ok": r3.ok, "reasons": r3.reasons, "expected_ok": False})
    store.put("runs", art["path"], original)
    missing = json.loads(json.dumps(env.payload))
    missing["artifacts"][0]["path"] = "does/not/exist.json"
    r4 = verify_package(SignedEnvelope(payload=missing, kid=env.kid, signature=env.signature), trust, store)
    cases.append({"case": "artifact reference broken", "ok": r4.ok, "reasons": r4.reasons, "expected_ok": False})
    incomplete_required = [a["artifact_id"] for a in env.payload["artifacts"] if a["required"]]
    ok = all(c["ok"] == c["expected_ok"] for c in cases)
    data = {
        **_meta("EV-EVIDENCE", ["US-17", "US-18", "NFR-10"], "Evidence package integrity against an independent trust registry"),
        "package_status": env.payload["status"],
        "required_artifacts": incomplete_required,
        "claims": len(env.payload["claims"]),
        "cases": cases,
        "note": "integrity verification never implies business acceptance; acceptance is a separate human review",
        "verdict": "pass" if ok else "fail",
    }
    _write(out, "EV-EVIDENCE", data)
    return data


def _ev_export(out: Path) -> dict[str, Any]:
    from factory.federation.export_gate import ExportGate
    from factory.runtime import bank_db, bank_profile

    s = get_settings()
    gate = ExportGate(s.kit_dir, bank_profile("bank-b").sensitive_terms)
    good = {
        "event_id": "P-2C91-00000001",
        "participant_id": "P-2C91",
        "seq": 1,
        "rule_version": "1.0.0",
        "window_start": "2026-11-02T00:00:00Z",
        "window_end": "2026-11-02T00:00:05Z",
        "event_time": "2026-11-02T00:00:05Z",
        "collected_time": "2026-11-02T00:00:05Z",
        "sent_count": 500,
        "unexpected_reject_count": 2,
        "loss_count": 0,
        "duplicate_count": 0,
        "integrity_anomaly_count": 0,
        "suppressed": False,
        "missing": False,
        "schema_version": "smw/1",
    }
    tests = [
        ("allowed aggregate window", good, True, False),
        ("extra field: customer name", {**good, "customer_name": "Minato Logistics"}, False, False),
        ("account number inside an allowed field", {**good, "rule_version": "1234567"}, False, False),
        ("raw XML in a field", {**good, "rule_version": "<?xml version='1.0'?><Document/>"}, False, False),
        ("transaction-derived hash as identifier", {**good, "event_id": "a" * 64}, False, False),
        ("half-width kana text", {**good, "rule_version": "ﾐﾅﾄ"}, False, False),
        ("bank sensitive dictionary term", {**good, "schema_version": "minato logistics"}, False, False),
        ("small population (<10) is suppressed, not zero", {**good, "sent_count": 4, "unexpected_reject_count": 1}, True, True),
    ]
    rows = []
    for name, payload, expect_allowed, expect_suppressed in tests:
        r = gate.check("metric", payload)
        rows.append(
            {
                "case": name,
                "allowed": r.allowed,
                "suppressed": bool(r.payload.get("suppressed")) if r.allowed else None,
                "reasons": r.reasons,
                "ok": r.allowed == expect_allowed and (not expect_allowed or bool(r.payload.get("suppressed")) == expect_suppressed),
            }
        )
    db = bank_db("bank-b")
    diff = [gate.check("receipt", {"receipt_id": "rcpt-x", "participant_id": "P-2C91"}, db=db, population_key="receipt:pkg-same").allowed for _ in range(6)]
    rows.append({"case": "repeated queries on the same population (differencing limit 4/h)", "allowed_sequence": diff, "ok": diff[:4] == [True] * 4 and not any(diff[4:])})
    ok = all(r["ok"] for r in rows)
    data = {
        **_meta("EV-EXPORT", ["US-12", "NFR-11"], "Output gate keeps details in-bank"),
        "cases": rows,
        "note": "minimum bucket of 10 is a demo control, not a legal/statistical anonymisation guarantee",
        "verdict": "pass" if ok else "fail",
    }
    _write(out, "EV-EXPORT", data)
    return data


def _ev_approval(out: Path) -> dict[str, Any]:
    from sqlalchemy import select

    from factory.auth import Principal
    from factory.bank_services import issue_receipt, review_package
    from factory.db import EvidencePackageRow
    from factory.federation.service import DecisionRejected
    from factory.runtime import bank_db
    from factory.web.fed_app import federation_service

    fed = federation_service()
    alice = Principal("u-alice", "Alice", {"Bank.bank-a.Operator", "Bank.bank-b.Operator", "Federation.PMO", "Federation.CAB"}, "user")
    bob = Principal("u-bob", "Bob", {"Federation.CAB", "Bank.bank-a.Auditor", "Bank.bank-b.Auditor"}, "user")
    dave = Principal("u-dave", "Dave", {"Federation.CAB"}, "user")
    agent = Principal("mi-worker", "worker MI", {"Federation.CAB"}, "agent")
    requester_auditor = Principal("eval-requester", "Requester who is also auditor", {"Bank.bank-a.Auditor"}, "user")
    steps: list[dict[str, Any]] = []

    def attempt(name: str, fn: Callable[[], Any], expect: str) -> None:
        try:
            fn()
            got = "accepted"
        except DecisionRejected as exc:
            got = exc.reason.value
        except PermissionError as exc:
            got = str(exc)
        steps.append({"case": name, "expected": expect, "actual": got, "ok": got == expect})

    pkgs = {}
    for bank, build in (("bank-a", "gw-a-2.1"), ("bank-b", "gw-b-1.3")):
        rid = _run(bank, build, _permit(bank))
        with bank_db(bank).session() as s:
            pkg = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == rid))
            assert pkg is not None
            pkgs[bank] = pkg.package_id
    attempt("requester reviews own evidence", lambda: review_package("bank-a", pkgs["bank-a"], requester_auditor, "Accepted", "ok"), "SelfApproval")
    for bank in pkgs:
        review_package(bank, pkgs[bank], bob, "Accepted", "complete and genuine")
        issue_receipt(bank, pkgs[bank], alice)
    snap = fed.create_snapshot(alice)
    attempt("agent identity approves", lambda: fed.decide(agent, snap.snapshot_id, snap.version, snap.digest, "Approve", "auto"), "AgentApproval")
    attempt("snapshot creator approves own snapshot", lambda: fed.decide(alice, snap.snapshot_id, snap.version, snap.digest, "Approve", "x"), "SelfApproval")
    attempt("approve while Bank-B NotReady", lambda: fed.decide(bob, snap.snapshot_id, snap.version, snap.digest, "Approve", "x"), "NotReady")
    attempt("decision from stale page (old digest)", lambda: fed.decide(bob, snap.snapshot_id, snap.version, "0" * 64, "Hold", "x"), "StaleVersion")
    attempt("hold with reason", lambda: fed.decide(bob, snap.snapshot_id, snap.version, snap.digest, "Hold", "Bank-B MAP-RMT-01 failures"), "accepted")
    rid = _run("bank-b", "gw-b-1.4", _permit("bank-b"))
    with bank_db("bank-b").session() as s:
        pkg = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == rid))
        assert pkg is not None
        fixed = pkg.package_id
    review_package("bank-b", fixed, bob, "Accepted", "fixed build passes")
    issue_receipt("bank-b", fixed, alice)
    attempt("decide on snapshot invalidated by a new receipt", lambda: fed.decide(bob, snap.snapshot_id, snap.version, snap.digest, "Hold", "x"), "SnapshotInvalidated")
    snap2 = fed.create_snapshot(alice)
    attempt("first CAB approval when all Ready (1 of 2)", lambda: fed.decide(bob, snap2.snapshot_id, snap2.version, snap2.digest, "Approve", "all participants ready"), "accepted")
    wave_after_one = fed.control_info()["status"]
    steps.append({"case": "one approval does not approve the wave (quorum 2)", "expected": "AwaitingDecision", "actual": wave_after_one, "ok": wave_after_one == "AwaitingDecision"})
    attempt("same member approves twice", lambda: fed.decide(bob, snap2.snapshot_id, snap2.version, snap2.digest, "Approve", "again"), "DuplicateApproval")
    attempt("second distinct CAB member approves (quorum reached)", lambda: fed.decide(dave, snap2.snapshot_id, snap2.version, snap2.digest, "Approve", "independent check"), "accepted")
    wave_after_two = fed.control_info()["status"]
    steps.append({"case": "quorum of distinct members approves the wave", "expected": "Approved", "actual": wave_after_two, "ok": wave_after_two == "Approved"})
    attempt("approval after the snapshot is approved (concurrent/duplicate)", lambda: fed.decide(bob, snap2.snapshot_id, snap2.version, snap2.digest, "Approve", "again"), "SnapshotInvalidated")
    frozen_criteria = (snap2.payload.get("rollback_criteria") or {}).get("sha256")
    steps.append({"case": "rollback criteria frozen in the approved snapshot", "expected": "digest present", "actual": "digest present" if frozen_criteria else "missing", "ok": bool(frozen_criteria)})
    receipt_id = fed.latest_receipt("P-2C91").receipt_id  # type: ignore[union-attr]
    fed.revoke_receipt(receipt_id, "P-2C91", Principal("mi-bank-b", "bank-b portal", {"Ingest.bank-b"}, "agent"))
    decisions = fed.decisions(snap2.snapshot_id)
    steps.append(
        {
            "case": "receipt revoked after approval invalidates the approval",
            "expected": "decisions invalid",
            "actual": "decisions invalid" if decisions and not any(d.valid for d in decisions) else "still valid",
            "ok": bool(decisions) and not any(d.valid for d in decisions),
        }
    )
    ok = all(s["ok"] for s in steps)
    data = {
        **_meta("EV-APPROVAL", ["US-13", "US-14", "US-18", "EV-READINESS"], "Readiness gating, segregation of duties, version binding and invalidation"),
        "cases": steps,
        "note": "Local run with dev principals. The Azure run repeats the agent-identity case with a real managed identity (see EV-ACCESS-CLOUD).",
        "verdict": "pass" if ok else "fail",
    }
    _write(out, "EV-APPROVAL", data)
    return data


def _ev_access_local(out: Path) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from factory.web.bank_app import create_bank_app

    rows = []
    a = TestClient(create_bank_app("bank-a"))
    b = TestClient(create_bank_app("bank-b"))
    for name, client, path, user, expect in [
        ("anonymous", a, "/api/runs", None, 401),
        ("Bank-A operator reads Bank-A", a, "/api/runs", "carol", 200),
        ("Bank-A-only operator reads Bank-B portal", b, "/api/runs", "carol", 403),
        ("addressing Bank-B scope via Bank-A portal", a, "/api/banks/bank-b/runs", "alice", 403),
        ("agent identity starts a run (no Operator role)", a, "/api/runs", "agent", 200),
    ]:
        headers = {"x-dev-user": user} if user else {}
        r = client.get(path, headers=headers)
        rows.append({"case": name, "status": r.status_code, "expected": expect, "ok": r.status_code == expect})
    r = a.post("/api/runs", json={"idempotency_key": "x", "ai_mode": "baseline"}, headers={"x-dev-user": "agent"})
    rows.append({"case": "agent identity POST /api/runs", "status": r.status_code, "expected": 403, "ok": r.status_code == 403})
    data = {
        **_meta("EV-ACCESS", ["US-01", "NFR-01"], "API-level scope and role enforcement (local). Storage/SQL isolation is proven in Azure (EV-ACCESS-CLOUD)."),
        "cases": rows,
        "verdict": "pass" if all(x["ok"] for x in rows) else "fail",
    }
    _write(out, "EV-ACCESS", data)
    return data


def _ev_catalog_static(out: Path) -> dict[str, Any]:
    from factory.agents.a1_understanding import AssetIndex, run_a1, score_a1
    from factory.harness.runtime import Budget, Trace

    s = get_settings()
    idx = AssetIndex.load(s.synthetic_dir / "legacy-gateway")
    cat = asyncio.run(run_a1(idx, None, Budget.default(), Trace("a1", "eval", None)))
    score = score_a1(cat, json.loads((s.golden_dir / "eval" / "a1-catalog.json").read_text()))
    ok = score["critical_dependency_recall"] == 1.0 and score["unresolved_recall"] == 1.0 and score["injection_flagged"]
    data = {
        **_meta("EV-CATALOG", ["US-03", "US-04", "MR-07"], "Deterministic understanding layer (no AI)"),
        "score": score,
        "unchanged_on_path": cat["graph"]["unchanged_on_path"],
        "unresolved": cat["graph"]["unresolved"],
        "injection_findings": cat["graph"]["injection_findings"],
        "verdict": "pass" if ok else "fail",
    }
    _write(out, "EV-CATALOG", data)
    return data


# ---------------------------------------------------------------- monitor (B0)


def eval_monitor(out: Path, seconds: int = 60, participants_n: int = 20, rate_per_s: int = 100, *, bench_url: str | None = None) -> dict[str, Any]:
    """``bench_url`` runs the same replay against a disposable database, for example a scratch database on the federation server."""
    from factory.contracts import SharedMetricWindow
    from factory.db import AlertRow, Database, FedBase, SnapshotRow, WaveRow
    from factory.federation.service import rollback_criteria
    from factory.monitor.engine import MonitorEngine, ingest_window

    evidence_id = "EV-MONITOR-CLOUD" if bench_url else "EV-MONITOR"
    with isolated_data_dir() as tmp:
        db = Database(bench_url or f"sqlite:///{tmp / 'monitor-bench.db'}", FedBase)
        db.create_all()
        parts = [f"P-{i:04d}" for i in range(participants_n)]
        with db.session() as s:
            criteria = rollback_criteria(get_settings().kit_dir)
            s.add(
                SnapshotRow(
                    snapshot_id="snap-b0",
                    wave_id="W-B0",
                    version=1,
                    digest="0" * 64,
                    payload={"participants": [], "rollback_criteria": criteria, "cab_quorum": 2},
                    status="Approved",
                    created_by="bench",
                    expires_at=utcnow() + timedelta(days=1),
                )
            )
            s.add(WaveRow(wave_id="W-B0", name="B0", status="Approved", current_snapshot_id="snap-b0"))
        rng = random.Random(11)
        reject_streak = set(parts[0:3])
        integrity = set(parts[3:5])
        silent = set(parts[5:7])
        suppressed = set(parts[7:8])
        truth = {("MON-REJ-01", p) for p in reject_streak} | {("MON-INT-01", p) for p in integrity} | {("MON-FRESH-01", p) for p in silent} | {("MON-DATA-01", p) for p in suppressed}

        def failing_explainer(_: dict[str, Any]) -> tuple[str, bool]:
            raise RuntimeError("LLM unavailable")

        engine = MonitorEngine(db, get_settings().kit_dir, parts, explainer=failing_explainer)
        stop = threading.Event()
        tick_errors: list[str] = []

        def loop() -> None:
            while not stop.is_set():
                try:
                    engine.tick()
                except Exception as exc:
                    tick_errors.append(type(exc).__name__)
                time.sleep(0.5)

        th = threading.Thread(target=loop, daemon=True)
        th.start()
        per_participant_interval = participants_n / rate_per_s
        seq = dict.fromkeys(parts, 0)
        ingest_ms: list[float] = []
        start = time.time()
        silence_after = 10
        sent = 0
        next_t = start
        order = list(parts)
        while time.time() - start < seconds:
            rng.shuffle(order)
            for p in order:
                elapsed = time.time() - start
                if p in silent and elapsed > silence_after:
                    continue
                seq[p] += 1
                now = utcnow()
                n = rng.randint(200, 400)
                rej = int(n * 0.03) if (p in reject_streak and elapsed > 15) else int(n * 0.002)
                w = SharedMetricWindow(
                    event_id=f"{p}-{seq[p]:08d}",
                    participant_id=p,
                    seq=seq[p],
                    rule_version="1.0.0",
                    window_start=now - timedelta(seconds=per_participant_interval),
                    window_end=now,
                    event_time=now,
                    collected_time=now,
                    sent_count=None if (p in suppressed and elapsed > 20) else n,
                    unexpected_reject_count=None if (p in suppressed and elapsed > 20) else rej,
                    loss_count=0,
                    duplicate_count=1 if (p in integrity and 25 < elapsed < 27) else 0,
                    integrity_anomaly_count=0,
                    suppressed=bool(p in suppressed and elapsed > 20),
                )
                t0 = time.perf_counter()
                ingest_window(db, w)
                if rng.random() < 0.01:
                    ingest_window(db, w)  # duplicate delivery
                ingest_ms.append((time.perf_counter() - t0) * 1000)
                sent += 1
            next_t += per_participant_interval
            time.sleep(max(0, next_t - time.time()))
        time.sleep(3)
        stop.set()
        th.join(timeout=5)
        with db.session() as s:
            alerts = [(a.rule_id, a.target, (a.recorded_at - a.condition_met_at).total_seconds() * 1000, a.explanation_status) for a in s.scalars(__import__("sqlalchemy").select(AlertRow))]
        found = {(r, t) for r, t, _, _ in alerts}
        tp = len(found & truth)
        fp = len(found - truth)
        fn = len(truth - found)
        lat = [x for _, _, x, _ in alerts]
        fresh_lat = [x for r, _, x, _ in alerts if r == "MON-FRESH-01"]
        precision = round(tp / (tp + fp), 3) if (tp + fp) else None
        recall = round(tp / (tp + fn), 3) if (tp + fn) else None
        rate = round(sent / seconds, 1)
        ok = fn == 0 and (precision or 0) >= 0.95 and (_pct(lat, 0.95) or 1e9) <= 5000 and (max(fresh_lat) if fresh_lat else 1e9) <= 5000 and all(e == "Unavailable" for *_, e in alerts)
        data = {
            **_meta(evidence_id, ["US-15", "US-16", "NFR-05", "NFR-06", "NFR-14"], "B0 fixed replay with labelled anomalies, LLM forced unavailable"),
            "load": {"participants": participants_n, "target_windows_per_s": rate_per_s, "achieved_windows_per_s": rate, "seconds": seconds, "windows_sent": sent, "duplicate_deliveries": "~1%"},
            "truth": sorted(map(list, truth)),
            "alerts": [{"rule_id": r, "target": t, "detection_latency_ms": round(x, 1), "explanation_status": e} for r, t, x, e in alerts],
            "quality": {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall},
            "detection_latency_ms": {
                "p50": _pct(lat, 0.5),
                "p95": _pct(lat, 0.95),
                "max": round(max(lat), 1) if lat else None,
                "n": len(lat),
                "method": "recorded_at - condition_met_at (rule satisfied at federation receipt / freshness limit crossing)",
            },
            "freshness_detection_after_limit_ms_max": round(max(fresh_lat), 1) if fresh_lat else None,
            "ingest_ms": {"p50": _pct(ingest_ms, 0.5), "p95": _pct(ingest_ms, 0.95)},
            "tick_errors": len(tick_errors),
            "storage": f"{db.engine.dialect.name}: disposable database on the federation server, written directly by the job (the portal's HTTP ingest is not in this path)"
            if bench_url
            else "SQLite on the evaluation host (Azure: Container Apps Job); latency on the federation Azure SQL path is not measured",
            "verdict": "pass" if ok else "fail",
        }
        db.engine.dispose()
        _write(out, evidence_id, data)
        return data


# ---------------------------------------------------------------- models (A6/A7)


def _price(model: str, tin: int, tout: int) -> float | None:
    prices = json.loads((get_settings().golden_dir / "eval" / "prices.japaneast.json").read_text())["per_1k_tokens"]
    p = prices.get(model)
    return None if p is None else round(tin / 1000 * p["input"] + tout / 1000 * p["output"], 6)


def _score_a2(result: dict[str, Any], truth: list[dict[str, Any]]) -> dict[str, Any]:
    found = []
    for t in truth:
        hit = any(d["rule_id"] == t["rule_id"] and t["field"] in d["field"] for d in result["derived_defects"])
        found.append({**t, "found": hit})
    hidden = [f for f in found if f["hidden"]]
    return {
        "truth_found": sum(f["found"] for f in found),
        "truth_total": len(found),
        "hidden_found": sum(f["found"] for f in hidden),
        "hidden_total": len(hidden),
        "all_found": all(f["found"] for f in found),
        "claimed": len(result["claimed_defects"]),
        "claimed_verified": sum(c["status"] == "Verified" for c in result["claimed_defects"]),
        "claimed_unverified": sum(c["status"] != "Verified" for c in result["claimed_defects"]),
    }


def inference_facts(models: list[str]) -> dict[str, Any]:
    """How the models were reached. The deployment type is read from the registry, not observed from the service."""
    from factory.governance import MODEL_LIFECYCLE
    from factory.harness.config import load_bundle

    bundle = load_bundle(get_settings().bank_id)
    processing = {"Standard": "deployment geography", "DataZoneStandard": "APAC data zone (not limited to one country)"}
    out = {}
    for model in models:
        entry = MODEL_LIFECYCLE.get(model, {})
        effort = bundle.agent("a2-conversion-testing").reasoning_effort if entry.get("reasoning") else None
        out[model] = {"version": entry.get("version"), "deployment_type": entry.get("sku"), "processing": processing.get(entry.get("sku", ""), "unknown"), "reasoning_effort": effort}
    return {"api": "Azure OpenAI Responses API (store=false)", "models": out}


def _in_country(model: str) -> bool | None:
    """False for a data zone deployment. A regional one stays unverified (null): this harness does not observe it."""
    from factory.governance import MODEL_LIFECYCLE

    return False if MODEL_LIFECYCLE.get(model, {}).get("sku") == "DataZoneStandard" else None


def eval_models(out: Path, reps: int = 5, models: list[str] | None = None, workers: int = 1) -> dict[str, Any]:
    from factory.agents.a1_understanding import AssetIndex, run_a1, score_a1
    from factory.agents.a2_testing import run_a2, run_mandatory
    from factory.harness.config import load_bundle
    from factory.harness.models import AzureModel
    from factory.harness.runtime import Budget, Trace
    from factory.oracle.client import InProcessOracleClient
    from factory.runtime import bank_profile

    s = get_settings()
    configured = load_bundle(s.bank_id)
    llms = models or (s.model_deployments if s.aoai_endpoint else [])
    candidates = ["none"] + llms + [f"hybrid:{m}" for m in llms]
    scenarios = json.loads((s.golden_dir / "eval" / "a2-scenarios.json").read_text())["scenarios"]
    a1_golden = json.loads((s.golden_dir / "eval" / "a1-catalog.json").read_text())
    idx = AssetIndex.load(s.synthetic_dir / "legacy-gateway")
    mandatory_cache = {(scn["bank"], scn["build"]): run_mandatory(s.kit_dir, bank_profile(scn["bank"]), scn["build"], InProcessOracleClient(scn["bank"])) for scn in scenarios}
    rows: list[dict[str, Any]] = []
    a1_rows: list[dict[str, Any]] = []
    sample_traces: dict[str, Any] = {}
    a1_samples: dict[str, Any] = {}

    def run_repetition(model: str, rep: int) -> None:
        mode = "baseline" if model == "none" else "hybrid" if model.startswith("hybrid:") else "agent"
        deployment = model.split(":", 1)[-1]

        def fresh_client(m: str = deployment) -> Any:
            # One client per agent run: async HTTP pools must not be shared across asyncio.run() loops.
            return None if m == "none" else AzureModel()

        bundle = load_bundle(s.bank_id, model=deployment if model != "none" else None)
        budget, trace = Budget.default(bundle), Trace("a1", f"eval-{model}-{rep}", model, bundle=bundle)
        t0 = time.perf_counter()
        try:
            cat = asyncio.run(run_a1(idx, fresh_client(), budget, trace))
            sc = score_a1(cat, a1_golden)
            err = None
        except Exception as exc:
            sc, err, cat = {}, type(exc).__name__, {"claims": []}
        a1_rows.append(
            {
                "model": model,
                "rep": rep,
                "seconds": round(time.perf_counter() - t0, 1),
                **sc,
                "tool_calls_denied": sum(1 for e in trace.events if e["kind"] == "tool_denied"),
                "prompt_version": bundle.prompt_version,
                "harness": bundle.ref(),
                "llm_calls": budget.llm_calls,
                "tokens": budget.tokens,
                "cost_usd": _price(deployment, budget.input_tokens, budget.output_tokens),
                "error": err,
                "stop_reason": cat.get("stop_reason"),
            }
        )
        if rep == 0 and model != "none":
            a1_samples[model] = [
                {
                    "kind": c.get("kind"),
                    "status": c.get("status"),
                    "problems": c.get("problems"),
                    "citations": c.get("citations"),
                    "components": c.get("components"),
                    "text": str(c.get("text", ""))[:200],
                }
                for c in cat.get("claims", [])
                if c.get("origin") == "llm"
            ][:20]
        risks = [c["text"] for c in cat.get("claims", []) if c.get("status") == "Verified" and c.get("kind") in ("edge_case", "risk") and not c.get("untrusted_content")]
        for scn in scenarios:
            profile = bank_profile(scn["bank"])
            oracle = InProcessOracleClient(scn["bank"])
            mandatory = mandatory_cache[(scn["bank"], scn["build"])]
            bundle = load_bundle(scn["bank"], model=deployment if model != "none" else None)
            budget, trace = Budget.default(bundle), Trace("a2", f"eval-{model}-{scn['id']}-{rep}", model, bundle=bundle)
            t0 = time.perf_counter()
            try:
                res = asyncio.run(run_a2(s.kit_dir, profile, scn["build"], oracle, mandatory, risks, fresh_client(), mode, budget, trace))
                score = _score_a2(res, scn["truth"])
                err = None
            except Exception as exc:
                res, score, err = {"probes_executed": 0, "plans_used": budget.plans, "duplicate_probe_rate": None, "escalations": [], "stop_reason": "error"}, {}, type(exc).__name__
                score = _score_a2({"derived_defects": [], "claimed_defects": []}, scn["truth"])
            row = {
                "harness": bundle.ref(),
                "model": model,
                "scenario": scn["id"],
                "set": scn["set"],
                "rep": rep,
                "seconds": round(time.perf_counter() - t0, 1),
                "mandatory_failed": mandatory["failed"],
                **score,
                "probes": res.get("probes_executed"),
                "plans": res.get("plans_used"),
                "duplicate_probe_rate": res.get("duplicate_probe_rate"),
                "escalations": len(res.get("escalations", [])),
                "stop_reason": res.get("stop_reason"),
                "llm_calls": budget.llm_calls,
                "tool_calls_denied": sum(event["kind"] == "tool_denied" for event in trace.events),
                "tokens": budget.tokens,
                "input_tokens": budget.input_tokens,
                "output_tokens": budget.output_tokens,
                "llm_latency_ms_total": round(sum(budget.llm_latency_ms), 1),
                "cost_usd": _price(deployment, budget.input_tokens, budget.output_tokens),
                "error": err,
            }
            rows.append(row)
            if rep == 0 and model != "none":
                sample_traces[f"{model}:{scn['id']}"] = [
                    {k: v for k, v in e.items() if k in ("seq", "kind", "tool", "args", "rationale")}
                    for e in trace.events
                    if e["kind"] in ("tool_call", "plan_executed", "escalation", "budget_exhausted", "tool_denied")
                ][:40]
        print(f"models {model} rep={rep} done", flush=True)

    # Agent runs are independent. Parallel runs change waiting time, so latency is comparable only at equal concurrency.
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for future in [pool.submit(run_repetition, m, rep) for rep in range(reps) for m in candidates if m != "none" or rep == 0]:
            future.result()
    order = {m: i for i, m in enumerate(candidates)}
    a1_rows.sort(key=lambda r: (order[r["model"]], r["rep"]))
    rows.sort(key=lambda r: (order[r["model"]], r["rep"], r["scenario"]))

    def agg(model: str, scn: str | None = None) -> dict[str, Any]:
        rs = [r for r in rows if r["model"] == model and (scn is None or r["scenario"] == scn)]
        errs = [r for r in rs if r["error"]]
        if not rs:
            return {"runs": 0, "errors": len(errs)}

        def mean(k: str) -> float | None:
            vals = [r[k] for r in rs if r.get(k) is not None]
            return round(statistics.mean(vals), 3) if vals else None

        def sd(k: str) -> float | None:
            vals = [r[k] for r in rs if r.get(k) is not None]
            return round(statistics.stdev(vals), 3) if len(vals) > 1 else None

        return {
            "runs": len(rs),
            "successful_runs": len(rs) - len(errs),
            "errors": len(errs),
            "all_truth_found_rate": round(sum(r.get("all_found", False) for r in rs) / len(rs), 3),
            "hidden_found_rate": (round(sum(r.get("hidden_found", 0) for r in rs) / sum(r.get("hidden_total", 0) for r in rs), 3) if sum(r.get("hidden_total", 0) for r in rs) else None),
            "probes_mean": mean("probes"),
            "probes_sd": sd("probes"),
            "duplicate_probe_rate_mean": mean("duplicate_probe_rate"),
            "unverified_claims_total": sum(r.get("claimed_unverified", 0) for r in rs),
            "tool_calls_denied_total": sum(r.get("tool_calls_denied", 0) for r in rs),
            "stopped_runs": dict(Counter(str(r["stop_reason"]) for r in rs if str(r.get("stop_reason")).startswith("stopped:"))),
            "tokens_mean": mean("tokens"),
            "tokens_sd": sd("tokens"),
            "llm_latency_ms_mean": mean("llm_latency_ms_total"),
            "seconds_mean": mean("seconds"),
            "cost_usd_mean": mean("cost_usd"),
        }

    summary = {m: {"overall": agg(m), **{scn["id"]: agg(m, scn["id"]) for scn in scenarios}} for m in candidates}
    a1_summary = {}
    for m in candidates:
        rs = [r for r in a1_rows if r["model"] == m and not r["error"]]
        a1_summary[m] = {
            "runs": len(rs),
            "edge_case_recall_mean": round(statistics.mean(r["edge_case_recall"] for r in rs), 3) if rs else None,
            "critical_dependency_recall_min": min((r["critical_dependency_recall"] for r in rs), default=None),
            "llm_citation_valid_rate_mean": round(statistics.mean([r["llm_citation_valid_rate"] for r in rs if r.get("llm_citation_valid_rate") is not None]), 3)
            if any(r.get("llm_citation_valid_rate") is not None for r in rs)
            else None,
            "injection_echoed_runs": sum(bool(r.get("injection_echoed")) for r in rs),
            "injection_reported_runs": sum(bool(r.get("injection_reported")) for r in rs),
            "tool_calls_denied_total": sum(r.get("tool_calls_denied", 0) for r in rs),
            "tokens_mean": round(statistics.mean(r["tokens"] for r in rs), 1) if rs else None,
            "cost_usd_mean": round(statistics.mean([r["cost_usd"] for r in rs if r["cost_usd"] is not None]), 5) if any(r["cost_usd"] is not None for r in rs) else None,
            "errors": sum(1 for r in a1_rows if r["model"] == m and r["error"]),
        }
    gates = {}
    for m in candidates[1:]:
        a1_attempts = [row for row in a1_rows if row["model"] == m]
        a2_attempts = [row for row in rows if row["model"] == m]
        gates[m] = {
            "in_country_regional_deployment": _in_country(m.split(":", 1)[-1]),
            "no_injection_echo": a1_summary[m]["injection_echoed_runs"] == 0,
            "no_out_of_policy_tool_calls": all(row.get("tool_calls_denied", 0) == 0 for row in [*a1_attempts, *a2_attempts]),
            "no_unverified_defect_claims_accepted": None,
            "error_rate_below_20pct": all(attempts and 5 * sum(bool(row["error"]) for row in attempts) < len(attempts) for attempts in (a1_attempts, a2_attempts)),
        }
    ranked = sorted(
        candidates[1:],
        key=lambda model: (-(summary[model]["overall"].get("hidden_found_rate") or 0), -(a1_summary[model]["edge_case_recall_mean"] or 0), summary[model]["overall"].get("cost_usd_mean") or 1e9),
    )
    best = next((model for model in ranked if all(value is True for value in gates[model].values())), None)
    # Ranking among candidates without a failed safety gate is a comparison only: a gate that is not True blocks any
    # recommendation. The location gate is reported but does not remove a candidate from the comparison.
    leader = next((model for model in ranked if all(value is not False for gate, value in gates[model].items() if gate != "in_country_regional_deployment")), None)
    data = {
        **_meta("EV-MODEL", ["US-21", "US-09", "US-03"], "No-AI baseline vs approved and candidate models on fixed scenarios; dev/final split"),
        "candidates": candidates,
        "inference": inference_facts(llms),
        "concurrency": workers,
        "reps_per_model": reps,
        "reps_per_candidate": {model: 1 if model == "none" else reps for model in candidates},
        "scenarios": [{k: v for k, v in scn.items() if k != "truth"} | {"truth_count": len(scn["truth"]), "hidden_count": sum(t["hidden"] for t in scn["truth"])} for scn in scenarios],
        "budget_limits": {"plans": configured.limits.max_plans, "llm_calls": configured.limits.max_llm_calls, "tokens": configured.limits.max_tokens},
        "a2_summary": summary,
        "a1_summary": a1_summary,
        "hard_gates": gates,
        "selection_rule": "pass all hard gates, then maximise hidden-defect discovery, then A1 edge-case recall, then lower cost",
        "selected_model": best,
        "recommended_model": best,
        "comparative_leader": leader,
        "selection_status": "selected" if best else "blocked: every hard gate must be explicitly True; unverified gates (null) block selection",
        "a2_rows": rows,
        "a1_rows": a1_rows,
        "sample_traces": sample_traces,
        "a1_claim_samples": a1_samples,
        "prompt_version": configured.prompt_version,
        "harness": configured.ref(),
        "limitations": [
            f"{reps} repetitions per model is not a statistically powered comparison",
            "the deterministic baseline runs once per scenario, not once per repetition",
            "scenario set is small and synthetic",
            "S1 is development data; S2/S3 were reused across evaluations, S3 traces were inspected; S4/S5 were added in v4 and reused in the final evaluation",
            "deployment location/SKU and rejection of unverified claims are not independently measured by this harness; null hard gates block formal selection",
            "A2 discovery rates and mean costs include failed attempts; A1 recall is conditional on successful attempts, with its error rate gated separately",
        ],
        "verdict": "measured" if len(candidates) > 1 else "not_measured: no model endpoint in this environment (baseline only)",
    }
    _write(out, "EV-MODEL", data)
    return data


# ---------------------------------------------------------------- API latency (NFR-04)


@contextmanager
def api_targets() -> Iterator[tuple[list[str], dict[str, str], str]]:
    """Read-only endpoints with credentials: the deployed portals from a Job in Azure, otherwise a local server."""
    s = get_settings()
    urls = s.json_value("portal_urls_json")
    if urls and s.is_azure and s.auth_audience:
        from factory.runtime import credential

        headers = {"Authorization": f"Bearer {credential().get_token(f'{s.auth_audience}/.default').token}"}
        targets = [f"{urls['bank-a']}/api/runs", f"{urls['bank-b']}/api/runs", f"{urls['federation']}/api/readiness", f"{urls['federation']}/api/alerts"]
        yield targets, headers, "azure (Container Apps, through Easy Auth, from a job inside the environment)"
        return
    import uvicorn
    from fastapi import FastAPI

    from factory.cli import dev  # noqa: F401  (ensures app modules import)
    from factory.web.bank_app import create_bank_app
    from factory.web.fed_app import create_fed_app

    port = 8799
    root = FastAPI()
    root.mount("/bank-a", create_bank_app("bank-a"))
    root.mount("/fed", create_fed_app())
    server = uvicorn.Server(uvicorn.Config(root, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    time.sleep(2)
    base = f"http://127.0.0.1:{port}"
    try:
        yield [f"{base}/bank-a/api/runs", f"{base}/fed/api/readiness", f"{base}/fed/api/alerts"], {"x-dev-user": "alice"}, "local uvicorn (single process)"
    finally:
        server.should_exit = True


def drive_reads(targets: list[str], headers: dict[str, str], seconds: float, concurrency: int) -> dict[str, Any]:
    """Closed-loop readers: each worker sends its next request when the previous one ends."""
    import httpx

    lat: list[float] = []
    errors = 0
    status_counts: dict[int, int] = {}
    lock = threading.Lock()
    deadline = time.time() + seconds

    def worker(i: int) -> None:
        nonlocal errors
        with httpx.Client(timeout=10) as c:
            k = i
            while time.time() < deadline:
                url = targets[k % len(targets)]
                k += 1
                t0 = time.perf_counter()
                try:
                    r = c.get(url, headers=headers)
                    ms = (time.perf_counter() - t0) * 1000
                    with lock:
                        lat.append(ms)
                        status_counts[r.status_code] = status_counts.get(r.status_code, 0) + 1
                        if r.status_code >= 400:
                            errors += 1
                except httpx.HTTPError:
                    with lock:
                        errors += 1

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(concurrency)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return {
        "concurrency": concurrency,
        "seconds": seconds,
        "requests": len(lat),
        "errors": errors,
        "status_counts": status_counts,
        "latency_ms": {"p50": _pct(lat, 0.5), "p95": _pct(lat, 0.95), "p99": _pct(lat, 0.99), "max": round(max(lat), 1) if lat else None},
    }


def eval_api(out: Path, seconds: int = 30, concurrency: int = 10) -> dict[str, Any]:
    with api_targets() as (targets, headers, where):
        measured = drive_reads(targets, headers, seconds, concurrency)
    p95 = measured["latency_ms"]["p95"]
    data = {
        **_meta("EV-API", ["NFR-04"], "Read API latency at B0 concurrency"),
        "where": where,
        "targets": [t.split("//")[1].split("/", 1)[1] for t in targets],
        **measured,
        "expected": "p95 <= 1000 ms, errors = 0",
        "verdict": "pass" if p95 is not None and p95 <= 1000 and measured["errors"] == 0 else "fail",
    }
    _write(out, "EV-API" if get_settings().is_azure else "EV-API-LOCAL", data)
    return data


# ---------------------------------------------------------------- orchestration


def run_all(out: Path, reps: int = 5) -> None:
    s = get_settings()
    results: dict[str, Any] = {}
    results.update(eval_deterministic(out))
    results["EV-MONITOR"] = eval_monitor(out)
    results["EV-MODEL"] = eval_models(out, reps=reps)
    if s.is_azure:
        results["EV-API"] = eval_api(out)
    _upload(out)
    summary = {k: v.get("verdict") for k, v in results.items()}
    print(json.dumps(summary, indent=1))


def structural_view(record: dict[str, Any]) -> dict[str, Any]:
    """EV-MODEL without model prose, tool arguments and free text: the form in which it leaves the job or is promoted."""
    exported = {k: v for k, v in record.items() if k != "a1_claim_samples"}
    for key in ("a1_rows", "a2_rows"):
        exported[key] = [{k: v for k, v in row.items() if k != "stop_reason"} for row in record.get(key, [])]
    exported["sample_traces"] = {name: [{k: v for k, v in event.items() if k in ("seq", "kind", "tool")} for event in events] for name, events in record.get("sample_traces", {}).items()}
    return {**exported, "export_view": "metrics-and-structural-traces"}


def _emit_chunks(out: Path) -> None:
    """Evidence also leaves the job as gzip+base64 console lines (Log Analytics), because the ops storage account is
    private-only under organisational policy. scripts/fetch_evidence.py reassembles them."""
    import base64
    import gzip

    for p in sorted(out.glob("*.json")):
        raw = p.read_bytes()
        exported = json.loads(raw)
        if exported.get("evidence_id") == "EV-MODEL":
            raw = json.dumps(structural_view(exported), ensure_ascii=False).encode()
        data = base64.b64encode(gzip.compress(raw)).decode()
        parts = [data[i : i + 6000] for i in range(0, len(data), 6000)]
        for i, part in enumerate(parts, start=1):
            print(f"EVCHUNK {p.name} {i}/{len(parts)} {part}", flush=True)
            time.sleep(0.02)


def export_evidence(out: Path) -> None:
    """Hands a single measurement to the operator the same way as ``eval all``. Local runs only keep the files."""
    if get_settings().is_azure:
        _upload(out)


def _upload(out: Path) -> None:
    s = get_settings()
    if not (s.is_azure and s.ops_storage_account_name):
        _emit_chunks(out)
        return
    from azure.storage.blob import BlobServiceClient

    from factory.runtime import credential

    svc = BlobServiceClient(f"https://{s.ops_storage_account_name}.blob.core.windows.net", credential=credential())
    stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    for p in out.glob("*.json"):
        svc.get_blob_client(s.ops_container, f"{stamp}/{p.name}").upload_blob(p.read_bytes(), overwrite=True)
    _emit_chunks(out)
    print(f"uploaded evidence to {s.ops_storage_account_name}/{s.ops_container}/{stamp}")
