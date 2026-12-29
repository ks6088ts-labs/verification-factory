from __future__ import annotations

import base64
import gzip
import importlib.util
import json
import re
from pathlib import Path

import pytest

from factory.eval import harness


@pytest.mark.parametrize("failure", ["a1_error", "a2_denied", "one_in_five_errors", "unverified_controls"])
def test_model_selection_does_not_pass_unmeasured_or_failed_gates(env, tmp_path, monkeypatch, failure):
    from factory.agents import a1_understanding, a2_testing
    from factory.harness import models

    monkeypatch.setattr(models, "AzureModel", lambda: object())

    async def understand(index, client, budget, trace):
        if client is not None and failure == "a1_error":
            raise RuntimeError("A1 failed")
        return {"claims": [], "stop_reason": "done"}

    monkeypatch.setattr(a1_understanding, "run_a1", understand)
    monkeypatch.setattr(
        a1_understanding,
        "score_a1",
        lambda catalog, golden: {"edge_case_recall": 0.5, "critical_dependency_recall": 1.0, "llm_citation_valid_rate": 1.0, "injection_echoed": False},
    )

    async def test_conversion(*args):
        trace = args[-1]
        if trace.model != "none" and failure == "one_in_five_errors" and trace.run_id.endswith("-0"):
            raise RuntimeError("one failed repetition")
        if trace.model != "none" and failure == "a2_denied":
            trace.add("tool_denied", tool="outside_policy")
        return {"derived_defects": [], "claimed_defects": [], "probes_executed": 1, "plans_used": 1, "duplicate_probe_rate": 0.0, "escalations": [], "stop_reason": "done"}

    monkeypatch.setattr(a2_testing, "run_a2", test_conversion)
    evidence = harness.eval_models(tmp_path, reps=5, models=["scripted"])
    gates = evidence["hard_gates"]["scripted"]
    if failure in ("a1_error", "one_in_five_errors"):
        assert gates["error_rate_below_20pct"] is False
    elif failure == "a2_denied":
        assert gates["no_out_of_policy_tool_calls"] is False
    else:
        assert gates["in_country_regional_deployment"] is None
        assert gates["no_unverified_defect_claims_accepted"] is None
    assert evidence["selected_model"] is None
    assert evidence["recommended_model"] is None  # a comparison leader with unconfirmed gates is not a recommendation


def _module(relative_path):
    module_path = Path(__file__).resolve().parents[1] / relative_path
    spec = importlib.util.spec_from_file_location(module_path.stem, module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _chunks(source="execution-a-replica", document=None):
    payload = document or {"evidence_id": "EV-TEST", "captured_at": "2026-11-02T00:00:00Z", "verdict": "pass"}
    encoded = base64.b64encode(gzip.compress(json.dumps(payload).encode())).decode()
    split = len(encoded) // 2
    return [["2026-11-02T00:00:00Z", source, f"EVCHUNK EV-TEST.json {index}/2 {part}"] for index, part in enumerate((encoded[:split], encoded[split:]), start=1)]


def test_evidence_chunks_are_bound_to_one_replica():
    fetch = _module("scripts/fetch_evidence.py")
    first = _chunks()
    second = _chunks("execution-b-replica")
    with pytest.raises(ValueError, match="multiple replicas"):
        fetch.reassemble(first + second)
    source, files = fetch.reassemble(first + second, "execution-b")
    assert source == "execution-b-replica"
    assert json.loads(files["EV-TEST.json"])["verdict"] == "pass"
    assert fetch.reassemble(first + first) == fetch.reassemble(first)


@pytest.mark.parametrize("problem", ["empty", "incomplete", "conflict", "filename", "count"])
def test_invalid_evidence_chunks_are_rejected(problem):
    fetch = _module("scripts/fetch_evidence.py")
    rows = _chunks()
    if problem == "empty":
        rows = []
    elif problem == "incomplete":
        rows.pop()
    elif problem == "conflict":
        rows.append([*rows[0][:2], rows[0][2] + "AAAA"])
    elif problem == "filename":
        rows[0][2] = rows[0][2].replace("EV-TEST.json", "../../EV-TEST.json")
    else:
        rows[0][2] = rows[0][2].replace("1/2", "1/3")
    with pytest.raises(ValueError):
        fetch.reassemble(rows)


@pytest.mark.parametrize("problem", [None, "missing_completion", "denial", "signature", "receipt", "empty"])
def test_cloud_e2e_requires_complete_matching_observations(problem):
    driver = _module("scripts/cloud_e2e.py")
    evidence_path = Path(__file__).resolve().parents[1] / "docs/evidence/EV-CLOUD-E2E.json"
    evidence = json.loads(evidence_path.read_text())
    if problem == "missing_completion":
        evidence["steps"] = [step for step in evidence["steps"] if not (step["step"] == "run finished" and step["bank"] == "bank-b")]
    elif problem == "denial":
        step = next(step for step in evidence["steps"] if step.get("expected") == 401)
        step.update(status=200, expected=200)
    elif problem == "signature":
        next(step for step in evidence["steps"] if "signature_ok" in step)["signature_ok"] = False
    elif problem == "receipt":
        next(step for step in evidence["steps"] if step["step"] == "federation readiness")["participants"][0]["reasons"] = ["RECEIPT_MISSING"]
    elif problem == "empty":
        evidence["steps"] = []
    errors = driver.validate_observations(evidence)
    assert bool(errors) is (problem is not None)


@pytest.mark.parametrize("requester_permit_status", [403, 303])
def test_cloud_e2e_protocol_2_requires_the_requester_permit_to_be_refused(requester_permit_status):
    driver = _module("scripts/cloud_e2e.py")
    evidence = json.loads((Path(__file__).resolve().parents[1] / "docs/evidence/EV-CLOUD-E2E.json").read_text())
    steps = []
    for step in evidence["steps"]:
        if step["step"] == "issue SimPermit":
            steps.append({"step": "requester tries to issue SimPermit (no ResilienceLead role)", "bank": step["bank"], "status": requester_permit_status, "expected": 403})
            steps.append({"step": "use SimPermit issued by a different human", "bank": step["bank"], "permit_id": "permit-000000000000"})
        else:
            steps.append(step)
    errors = driver.validate_observations({**evidence, "protocol": 2, "steps": steps})
    assert bool(errors) is (requester_permit_status != 403)


def _protocol_3_log(driver, demo: bool) -> dict:
    """A synthetic protocol 3 observation log that matches the scenario exactly."""
    steps: list[dict] = [{"step": "health", "target": target, "status": 200} for target in ("bank-a", "bank-b", "fed")]
    steps += [
        {"step": "anonymous API call is rejected by Easy Auth", "status": 401, "expected": 401},
        {"step": "Bank-A portal addressing Bank-B scope", "status": 403, "expected": 403},
    ]
    for phase, bank, _, qualification, passed, failed in driver.BASELINE_RUNS + (driver.REMEDIATION_RUNS if demo else ()):
        at = {"bank": bank, "phase": phase}
        if demo:
            steps.append({"step": "requester issues SimPermit (demo waiver: holds ResilienceLead)", **at, "status": 303, "permit_id": "permit-000000000000"})
        else:
            steps += [
                {"step": "requester tries to issue SimPermit (no ResilienceLead role)", **at, "status": 403, "expected": 403},
                {"step": "use SimPermit issued by a different human", **at, "permit_id": "permit-000000000000"},
            ]
        steps += [
            {"step": "start run (async accept)", **at, "status": 202},
            {"step": "run paused for legacy expert review", **at, "status": "WaitingForHuman", "reason": "CatalogReviewRequired"},
        ]
        if demo:
            steps.append({"step": "legacy expert reviews catalogue (demo waiver: requester, SoDWaivedDemo)", **at, "status": 201, "decision": "Approved"})
        else:
            steps += [
                {"step": "requester tries to review own catalogue (SelfApproval)", **at, "status": 403, "expected": 403},
                {"step": "legacy expert review observed", **at, "reviewed": True},
            ]
        steps += [
            {"step": "operator resumes run with SimPermit", **at, "status": 303},
            {
                "step": "run finished",
                **at,
                "status": "Completed",
                "qualification": qualification,
                "usage": {"llm_calls": 15, "tokens": 31000},
                "steps": {"a2_mandatory": {"suite_size": 200, "passed": passed, "failed": failed}},
            },
            {"step": "requester accepts evidence (demo waiver: holds Auditor)", **at, "status": 303}
            if demo
            else {"step": "requester tries to review evidence (no Auditor role)", **at, "status": 403, "expected": 403},
            {"step": "independent integrity verification in Azure (Key Vault-resolved key)", **at, "ok": True, "signature_ok": True, "reasons": []},
            {"step": "share receipt", **at, "status": 303},
        ]
    a_ready = {"participant_id": "P-7F3A", "readiness": "Ready", "reasons": []}
    if demo:
        baseline = [a_ready, {"participant_id": "P-2C91", "readiness": "NotReady", "reasons": ["MANDATORY_FAILED"]}]
    else:
        baseline = [
            {"participant_id": "P-7F3A", "readiness": "Unknown", "reasons": ["REVIEW_PENDING"]},
            {"participant_id": "P-2C91", "readiness": "NotReady", "reasons": ["MANDATORY_FAILED", "REVIEW_PENDING"]},
        ]
    steps += [
        {"step": "federation readiness", "phase": "baseline", "readiness": "NotReady", "participants": baseline},
        {"step": "PMO freezes snapshot", "phase": "baseline", "status": 303},
    ]
    if demo:
        steps += [
            {"step": "CAB approval of a NotReady snapshot is refused", "phase": "baseline", "status": 409, "detail": "NotReady"},
            {"step": "CAB holds the NotReady snapshot", "phase": "baseline", "status": 200, "outcome": "Hold"},
            {"step": "federation readiness", "phase": "remediation", "readiness": "Ready", "participants": [a_ready, {**a_ready, "participant_id": "P-2C91"}]},
            {"step": "PMO freezes snapshot", "phase": "remediation", "status": 303},
            {
                "step": "CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo)",
                "phase": "remediation",
                "status": 200,
                "outcome": "Approve",
                "snapshot_status": "Approved",
            },
            {"step": "wave control status", "phase": "remediation", "status": "Approved"},
        ]
    else:
        steps.append({"step": "requester (no CAB role) tries to approve", "phase": "baseline", "status": 403, "expected": 403})
    return {"protocol": 3, "sod_mode": "demo-waived" if demo else "governed", "steps": steps}


@pytest.mark.parametrize("demo", [True, False], ids=["demo", "governed"])
@pytest.mark.parametrize("problem", [None, "expert_gate_skipped", "usage_missing", "not_ready_approved", "self_review_allowed", "unknown_mode"])
def test_cloud_e2e_protocol_3_follows_the_expert_gate_and_sod_mode(demo, problem):
    driver = _module("scripts/cloud_e2e.py")
    log = _protocol_3_log(driver, demo)
    steps = log["steps"]
    if problem == "expert_gate_skipped":
        log["steps"] = [step for step in steps if not (step["step"] == "run paused for legacy expert review" and step["bank"] == "bank-b")]
    elif problem == "usage_missing":
        next(step for step in steps if step["step"] == "run finished")["usage"] = None
    elif problem == "not_ready_approved":
        name = "CAB approval of a NotReady snapshot is refused" if demo else "requester (no CAB role) tries to approve"
        next(step for step in steps if step["step"] == name)["status"] = 200
    elif problem == "self_review_allowed":
        if demo:
            next(step for step in steps if step["step"] == "run finished" and step.get("phase") == "remediation")["qualification"] = "Failed"
        else:
            next(step for step in steps if step["step"] == "requester tries to review own catalogue (SelfApproval)")["status"] = 201
    elif problem == "unknown_mode":
        log["sod_mode"] = "single"
    assert bool(driver.validate_observations(log)) is (problem is not None)


def test_evidence_index_does_not_invent_zero_results(tmp_path):
    index = _module("tools/evidence_index.py")
    index.EV = tmp_path
    index.main()
    text = (tmp_path / "README.ja.md").read_text()
    assert "未取得" in text
    assert "誤拒否 0" not in text
    assert "全件再開・二重確定 0" not in text
    assert "0/0" not in text
    english = (tmp_path / "README.md").read_text()
    assert "Not collected" in english
    assert "false rejects 0" not in english
    assert "0/0" not in english


def test_evidence_index_does_not_claim_failed_recovery_is_complete(tmp_path):
    index = _module("tools/evidence_index.py")
    index.EV = tmp_path
    (tmp_path / "EV-RECOVERY.json").write_text(
        json.dumps({"evidence_id": "EV-RECOVERY", "captured_at": "2026-11-02T00:00:00Z", "verdict": "fail", "actual": [{"final_status": "Failed", "duplicate_outbox_events": 2}]})
    )
    index.main()
    text = (tmp_path / "README.ja.md").read_text()
    assert "全件再開" not in text
    assert "Outbox重複 2" in text
    english = (tmp_path / "README.md").read_text()
    assert "successful resumptions 0/1" in english
    assert "duplicate Outbox events 2" in english


def test_evidence_index_handles_missing_e2e_usage():
    index = _module("tools/evidence_index.py")
    metric = index.e2e_metric({"steps": [{"step": "run finished", "bank": "bank-a", "qualification": "Incomplete", "usage": None}]})
    assert "未記録" in metric
    assert "not recorded" in index.e2e_metric({"steps": [{"step": "run finished", "bank": "bank-a", "qualification": "Incomplete", "usage": None}]}, "en")


def test_evidence_index_adds_dated_revalidation_beside_untouched_originals(tmp_path):
    index = _module("tools/evidence_index.py")
    index.EV = tmp_path
    (tmp_path / "azure").mkdir()
    original = {"evidence_id": "EV-CLOUD-E2E", "captured_at": "2026-11-02T00:00:00Z", "verdict": "recorded", "steps": []}
    (tmp_path / "EV-CLOUD-E2E.json").write_text(json.dumps(original))
    manifest = {"run_id": "20261212T000000Z-env", "azd_env": "env", "git": {"commit": "a" * 40}, "verdict": "fail", "steps": [{"step": "e2e", "verdict": "fail"}]}
    (tmp_path / "azure/EV-RUN.20261212.json").write_text(json.dumps(manifest))
    current = {
        **original,
        "captured_at": "2026-12-12T06:31:00Z",
        "verdict": "fail",
        "sod_mode": "demo-waived",
        "validation_errors": ["bank-b qualification"],
        "steps": [{"step": "run finished", "phase": "remediation", "bank": "bank-b", "qualification": "Incomplete", "usage": {"llm_calls": 11, "tokens": 34399}}],
    }
    (tmp_path / "azure/EV-CLOUD-E2E.20261212.json").write_text(json.dumps(current))
    (tmp_path / "azure/EV-CLOUD-E2E-FIRST.20261212.json").write_text(json.dumps({**current, "verdict": "fail"}))
    index.main()
    english = (tmp_path / "README.md").read_text()
    japanese = (tmp_path / "README.ja.md").read_text()
    assert "### Current-version Azure revalidation (2026-12-12)" in english and "### 現行版のAzure再検証 (2026-12-12)" in japanese
    assert "[EV-CLOUD-E2E](./EV-CLOUD-E2E.json)" in english and "[EV-CLOUD-E2E](./azure/EV-CLOUD-E2E.20261212.json)" in english
    assert "remediation bank-b Incomplete (11 calls, 34399 tokens)" in english and "Validation errors: bank-b qualification" in english
    assert "not segregation-of-duties evidence" in english and "職務分離の証拠ではない" in japanese
    assert "overall verdict **fail**" in english and "[EV-CLOUD-E2E-FIRST](./azure/EV-CLOUD-E2E-FIRST.20261212.json)" in english
    assert json.loads((tmp_path / "EV-CLOUD-E2E.json").read_text()) == original


def test_evidence_index_check_is_read_only_and_detects_both_outputs(tmp_path):
    index = _module("tools/evidence_index.py")
    index.EV = tmp_path
    assert index.main(check=True) == 1
    assert not list(tmp_path.iterdir())
    assert index.main() == 0
    assert index.main(check=True) == 0
    japanese = tmp_path / "README.ja.md"
    japanese.write_text("stale", encoding="utf-8")
    english_bytes = (tmp_path / "README.md").read_bytes()
    assert index.main(check=True) == 1
    assert japanese.read_text(encoding="utf-8") == "stale"
    assert (tmp_path / "README.md").read_bytes() == english_bytes
    japanese.unlink()
    assert index.main(check=True) == 1


def test_evidence_index_languages_share_records_links_values_and_verdicts(tmp_path, monkeypatch):
    index = _module("tools/evidence_index.py")
    root = Path(__file__).resolve().parents[1]
    original_directory = root / "docs/evidence"
    original_bytes = {path: path.read_bytes() for path in original_directory.rglob("*.json")}
    for path, content in original_bytes.items():
        target = tmp_path / path.relative_to(original_directory)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    reads = []
    original_load = index.load

    def recorded_load(name):
        reads.append(name)
        return original_load(name)

    index.EV = tmp_path
    monkeypatch.setattr(index, "load", recorded_load)
    assert index.main() == 0
    assert len(reads) == len(set(reads))
    english = (tmp_path / "README.md").read_text(encoding="utf-8")
    japanese = (tmp_path / "README.ja.md").read_text(encoding="utf-8")
    assert "[日本語](./README.ja.md)" in english
    assert "[English](./README.md)" in japanese
    assert re.findall(r"\[EV-[^\]]+\]\([^)]+\)", english) == re.findall(r"\[EV-[^\]]+\]\([^)]+\)", japanese)
    english_rows = [line.split("|")[1:-1] for line in english.splitlines() if line.startswith("| [EV-")]
    japanese_rows = [line.split("|")[1:-1] for line in japanese.splitlines() if line.startswith("| [EV-")]
    assert len(english_rows) == len(index.EVIDENCE_IDS) + sum(len(set(group) & set(index.EVIDENCE_IDS)) for group in index.dated_records().values())
    for en, ja in zip(english_rows, japanese_rows, strict=True):
        assert en[:2] == ja[:2]
        assert re.findall(r"\d+(?:\.\d+)?", en[3]) == re.findall(r"\d+(?:\.\d+)?", ja[3])
        assert en[-1] == ja[-1]
        if en[4].strip() == "Revalidation required (original record: pass)":
            assert ja[4].strip() == "要再検証（原記録: pass）"
        elif en[4].strip() == "measured (safety gates require revalidation)":
            assert ja[4].strip() == "measured（安全ゲート要再検証）"
        else:
            assert en[4] == ja[4]
    assert {path: path.read_bytes() for path in original_bytes} == original_bytes


def test_log_export_omits_model_text_without_modifying_private_evidence(tmp_path, capsys):
    original = {
        "evidence_id": "EV-MODEL",
        "captured_at": "2026-11-02T00:00:00Z",
        "a1_rows": [{"tokens": 100, "stop_reason": "SYNTHETIC_MODEL_TEXT"}],
        "a2_rows": [{"hidden_found": 1, "stop_reason": "SYNTHETIC_MODEL_TEXT"}],
        "a1_claim_samples": {"scripted": [{"text": "SYNTHETIC_MODEL_TEXT", "components": ["SYNTHETIC_MODEL_TEXT"]}]},
        "sample_traces": {"scripted:S1": [{"seq": 1, "kind": "tool_call", "tool": "run_probes", "args": {"text": "SYNTHETIC_MODEL_TEXT"}, "rationale": "SYNTHETIC_MODEL_TEXT"}]},
    }
    evidence_file = tmp_path / "EV-MODEL.json"
    evidence_file.write_text(json.dumps(original))
    raw = evidence_file.read_bytes()
    harness._emit_chunks(tmp_path)
    rows = [["2026-11-02T00:00:00Z", "replica-a", line] for line in capsys.readouterr().out.splitlines()]
    _, files = _module("scripts/fetch_evidence.py").reassemble(rows)
    exported = json.loads(files["EV-MODEL.json"])
    assert "SYNTHETIC_MODEL_TEXT" not in files["EV-MODEL.json"].decode()
    assert exported["a2_rows"][0]["hidden_found"] == 1
    assert exported["sample_traces"]["scripted:S1"][0]["tool"] == "run_probes"
    assert exported["export_view"] == "metrics-and-structural-traces"
    assert evidence_file.read_bytes() == raw


def _runs(monkeypatch, env="demoenv"):
    runs = _module("scripts/evidence_run.py")
    values = {"AZURE_ENV_NAME": env, "AZURE_RESOURCE_GROUP": f"rg-{env}", "SERVICE_APP_IMAGE_NAME": "registry.example/app:tag"}
    monkeypatch.setattr(runs, "_azd", lambda key: values.get(key, ""))
    monkeypatch.setattr(runs, "_git", lambda *args: "0" * 40 if args[0] == "rev-parse" else "")
    monkeypatch.delenv("EVIDENCE_RUN", raising=False)
    return runs


def _evidence(run_dir, name, verdict):
    (run_dir / name).write_text(json.dumps({"evidence_id": name.removesuffix(".json"), "captured_at": "2026-11-04T00:00:00Z", "verdict": verdict}))


def test_evidence_run_ids_are_utc_sortable_and_never_reused(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta, timezone

    runs = _runs(monkeypatch)
    jst = timezone(timedelta(hours=9))
    assert runs.run_id(datetime(2026, 11, 4, 11, 30, 6, tzinfo=jst), "demoenv") == "20261104T023006Z-demoenv"
    with pytest.raises(ValueError):
        runs.run_id(datetime(2026, 11, 4, tzinfo=UTC), "../escape")
    moment = datetime(2026, 11, 4, 2, 30, 6, tzinfo=UTC)
    run_dir = runs.create_run(tmp_path, now=moment)
    manifest = runs.load(run_dir)
    assert run_dir.name == "20261104T023006Z-demoenv"
    assert manifest["git"] == {"commit": "0" * 40, "dirty": False}
    assert manifest["deployment"]["resource_group"] == "rg-demoenv"
    assert manifest["completed_at"] is None and manifest["verdict"] is None
    with pytest.raises(FileExistsError):
        runs.create_run(tmp_path, now=moment)


def test_current_evidence_run_is_the_latest_open_run_of_the_environment(tmp_path, monkeypatch):
    from datetime import UTC, datetime

    runs = _runs(monkeypatch)
    assert runs.current_run(tmp_path) is None
    with pytest.raises(SystemExit, match="no open evidence run"):
        runs.require_current_run(tmp_path)
    older = runs.create_run(tmp_path, now=datetime(2026, 11, 3, tzinfo=UTC))
    newer = runs.create_run(tmp_path, now=datetime(2026, 11, 4, tzinfo=UTC))
    runs.create_run(tmp_path, env="other", now=datetime(2026, 11, 5, tzinfo=UTC))
    assert runs.current_run(tmp_path) == newer
    runs.finalize_run(newer)
    assert runs.current_run(tmp_path) == older
    monkeypatch.setenv("EVIDENCE_RUN", str(newer))
    assert runs.current_run(tmp_path) == newer
    monkeypatch.setenv("EVIDENCE_RUN", str(tmp_path))
    with pytest.raises(SystemExit):
        runs.current_run(tmp_path)


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        ({"e2e": "pass", "probe": "pass", "eval": "pass", "restore": "pass"}, "pass"),
        ({"e2e": "pass", "probe": "fail", "eval": "pass", "restore": "pass"}, "fail"),
        ({"e2e": "pass", "probe": "pass", "eval": "pass"}, "Incomplete"),
        ({"e2e": "pass", "probe": "pass", "eval": "Incomplete", "restore": "pass"}, "Incomplete"),
        ({"e2e": "pass", "probe": "pass", "eval": "pass", "restore": "pass", "pitr": "measured"}, "pass"),
        ({}, "Incomplete"),
    ],
)
def test_evidence_run_verdict_is_deterministic_and_unknown_is_not_pass(monkeypatch, steps, expected):
    runs = _runs(monkeypatch)
    assert runs.aggregate_verdict(runs.DEFAULT_STEPS, [{"step": name, "verdict": verdict} for name, verdict in steps.items()]) == expected
    assert runs.combine(["pass", "measured"]) == "pass"
    assert runs.combine(["pass", "running"]) == "Incomplete"
    assert runs.combine([]) == "Incomplete"


def test_evidence_run_records_files_keeps_attempts_and_finalizes_once(tmp_path, monkeypatch):
    runs = _runs(monkeypatch)
    run_dir = runs.create_run(tmp_path, expect=["eval", "restore"])
    _evidence(run_dir, "EV-ORACLE.json", "pass")
    _evidence(run_dir, "EV-MODEL.json", "measured")
    _evidence(run_dir, "EV-RESTORE.json", "pass")
    assert runs.record_step(run_dir, "eval", files=["EV-ORACLE.json", "EV-MODEL.json"])["verdict"] == "pass"
    runs.record_step(run_dir, "restore", verdict="fail", data={"reason": "no restored database"})
    assert runs.record_step(run_dir, "restore", files=["EV-RESTORE.json"])["verdict"] == "pass"
    with pytest.raises(ValueError):
        runs.record_step(run_dir, "restore", files=["EV-RESTORE.json"], verdict="pass")
    with pytest.raises(SystemExit, match="append-only"):
        runs.refuse_overwrite(run_dir, ["EV-RESTORE.json"])
    runs.refuse_overwrite(tmp_path, ["EV-RESTORE.json"])
    assert runs.finalize_run(run_dir) == "pass"
    assert [entry["verdict"] for entry in runs.load(run_dir)["steps"]] == ["pass", "fail", "pass"]
    with pytest.raises(SystemExit, match="already finalized"):
        runs.finalize_run(run_dir)
    with pytest.raises(SystemExit, match="finalized"):
        runs.record_step(run_dir, "eval", verdict="pass")


def test_evidence_run_refuses_to_finalize_edited_evidence(tmp_path, monkeypatch):
    runs = _runs(monkeypatch)
    run_dir = runs.create_run(tmp_path, expect=["probe"])
    _evidence(run_dir, "EV-ACCESS-CLOUD.json", "fail")
    runs.record_step(run_dir, "probe", files=["EV-ACCESS-CLOUD.json"])
    _evidence(run_dir, "EV-ACCESS-CLOUD.json", "pass")
    with pytest.raises(SystemExit, match="changed after it was recorded"):
        runs.finalize_run(run_dir)


def _line(source, document=None):
    payload = document or {"evidence_id": "EV-RESTORE", "captured_at": "2026-11-04T00:00:00Z", "verdict": "pass"}
    return ["2026-11-04T00:00:00Z", source, json.dumps(payload)]


@pytest.mark.parametrize("problem", ["none", "empty", "other_execution", "two_lines", "two_replicas", "bad_identity"])
def test_single_line_job_evidence_is_bound_to_one_execution(problem):
    fetch = _module("scripts/fetch_evidence.py")
    rows = [_line("restore-x-replica"), _line("restore-y-replica", {"evidence_id": "EV-RESTORE", "captured_at": "t", "verdict": "fail"})]
    if problem == "none":
        source, files = fetch.single_json_line([*rows, rows[0]], "restore-x")
        assert source == "restore-x-replica"
        assert json.loads(files["EV-RESTORE.json"])["verdict"] == "pass"
        return
    execution = "restore-x"
    if problem == "empty":
        rows = []
    elif problem == "other_execution":
        execution = "restore-z"
    elif problem == "two_lines":
        rows.append(_line("restore-x-replica", {"evidence_id": "EV-RESTORE", "captured_at": "later", "verdict": "pass"}))
    elif problem == "two_replicas":
        rows.append(_line("restore-x-other"))
    else:
        rows = [_line("restore-x-replica", {"evidence_id": "../EV-RESTORE", "captured_at": "t"})]
    with pytest.raises(ValueError):
        fetch.single_json_line(rows, execution)


def test_fetched_evidence_is_recorded_in_the_open_run_without_overwriting(tmp_path, monkeypatch):
    fetch = _module("scripts/fetch_evidence.py")
    runs = _runs(monkeypatch)
    monkeypatch.setattr(fetch, "evidence_run", runs)
    run_dir = runs.create_run(tmp_path, expect=["restore"])
    _, files = fetch.single_json_line([_line("restore-x-replica")], "restore-x")
    fetch.write_evidence(run_dir, files, "restore-x-replica", "restore")
    step = runs.load(run_dir)["steps"][0]
    assert (step["step"], step["execution"], step["verdict"]) == ("restore", "restore-x-replica", "pass")
    with pytest.raises(SystemExit, match="append-only"):
        fetch.write_evidence(run_dir, files, "restore-x-replica", "restore")
    assert len(runs.load(run_dir)["steps"]) == 1
