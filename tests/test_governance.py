"""Governance conformance: the case's agent autonomy table, human-only actions, no production path, SimPermit
segregation of duties, CAB quorum and the pre-agreed rollback criteria. These tests fail if a new route, tool or
agent appears without being classified."""

from __future__ import annotations

import re
import uuid

import pytest
from fastapi.testclient import TestClient

from factory.eval import harness

# Every mutating route must be classified; an unclassified POST route fails the inventory test.
BANK_HUMAN_ONLY = {
    "/permits",
    "/permits/{permit_id}/revoke",
    "/drill-envs/{env_id}/confirm-cleanup",
    "/evidence/{package_id}/review",
    "/evidence/{package_id}/receipt",
    "/runs/{run_id}/catalog-review",
    "/api/runs/{run_id}/catalog-review",
    "/evidence/{package_id}/resubmit",
    "/evidence/{package_id}/closure",
}
BANK_OPERATOR = {"/runs", "/api/runs", "/runs/{run_id}/cancel", "/runs/{run_id}/resume", "/wave/inject"}
BANK_READ_OR_DENY = {"/api/evidence/{package_id}/verify", "/api/banks/{other_bank}/{rest:path}"}
FED_HUMAN_ONLY = {"/waves/{wave_id}/snapshots", "/snapshots/{snapshot_id}/decision", "/api/snapshots/{snapshot_id}/decision", "/alerts/{alert_id}/decision"}
FED_INGEST = {"/api/ingest/receipts", "/api/ingest/receipts/{receipt_id}/revoke", "/api/ingest/metrics"}
PRODUCTION_WORDS = re.compile(r"cutover|rollback|roll-back|failover|switch|prod|settle|payment|execute", re.I)


def _post_paths(app):
    return {r.path for r in app.routes if "POST" in getattr(r, "methods", set())}


def _all_paths(app):
    return {r.path for r in app.routes if hasattr(r, "methods")}


@pytest.fixture()
def apps(env, monkeypatch):
    from factory import auth

    all_roles = ["Bank.bank-a.Operator", "Bank.bank-a.Auditor", "Bank.bank-a.ResilienceLead", "Bank.bank-a.LegacyExpert", "Federation.PMO", "Federation.CAB", "Federation.Reader"]
    monkeypatch.setitem(auth.DEV_USERS, "rogue-mi", {"oid": "dev-rogue-mi", "name": "mis-assigned managed identity", "roles": all_roles, "app": True})
    monkeypatch.setitem(auth.DEV_USERS, "erin", {"oid": "dev-erin", "name": "Erin (operator and resilience lead)", "roles": ["Bank.bank-a.Operator", "Bank.bank-a.ResilienceLead"]})
    from factory.web.bank_app import create_bank_app
    from factory.web.fed_app import create_fed_app

    return create_bank_app("bank-a"), create_fed_app()


def test_charter_matches_the_case_autonomy_table():
    from factory.governance import CHARTER

    assert [(c.agent_id, c.autonomy) for c in CHARTER] == [("A1", "L4"), ("A2", "L4"), ("A3", "L3"), ("A4", "L2"), ("A5", "L4")]
    by_id = {c.agent_id: c for c in CHARTER}
    assert by_id["A3"].tools == {"get_permit", "run_drill", "finish"}
    assert not by_id["A4"].tools and not by_id["A5"].tools  # L2 explainer and draft compiler hold no tools
    for c in CHARTER:
        assert not {t for t in c.tools if PRODUCTION_WORDS.search(t)}
        assert c.human_gate
        # Accountability stays with humans: every agent has a human owner role and the case's executive sponsor.
        assert c.owner and c.owner.split(" ")[0] in {"Federation.PMO", "Bank.<bank>.ResilienceLead"}
        assert c.sponsor == "Consortium CIO council"
    assert by_id["A3"].owner == "Bank.<bank>.ResilienceLead"


def test_governance_view_lists_owner_sponsor_and_policy_state(apps, monkeypatch):
    from factory.config import reset_settings_cache

    b = TestClient(apps[0])
    view = b.get("/api/governance", headers={"x-dev-user": "alice"}).json()
    assert {a["agent_id"]: (a["autonomy"], bool(a["owner"]), a["sponsor"]) for a in view["agents"]}["A3"] == ("L3", True, "Consortium CIO council")
    assert view["prompt_version"] and view["runtime_policy"] == {"status": "off"}
    monkeypatch.setenv("FACTORY_RUNTIME_POLICY", "default")
    reset_settings_cache()
    policy = b.get("/api/governance", headers={"x-dev-user": "alice"}).json()["runtime_policy"]
    assert policy["status"] == "enforced" and len(policy["sha256"]) == 64 and policy["rules"] >= 5
    monkeypatch.setenv("FACTORY_RUNTIME_POLICY", "/nonexistent/policy.json")
    reset_settings_cache()
    assert b.get("/api/governance", headers={"x-dev-user": "alice"}).json()["runtime_policy"]["status"] == "invalid"
    monkeypatch.delenv("FACTORY_RUNTIME_POLICY")
    reset_settings_cache()


def test_build_agent_refuses_undeclared_agents_and_tools():
    from factory.governance import CharterViolation
    from factory.harness.runtime import Budget, Trace, build_agent
    from factory.harness.tools import tool

    @tool(name="send_payment", description="not allowed")
    def send_payment() -> str:
        return "no"

    budget, trace = Budget(1, 1, 100), Trace("x", "r", None)
    with pytest.raises(CharterViolation):
        build_agent(object(), "a3-resilience-drill", [send_payment], budget, trace)
    with pytest.raises(CharterViolation):
        build_agent(object(), "a6-unchartered", [], budget, trace)


def test_route_inventory_is_classified_and_has_no_production_path(apps):
    bank, fed = apps
    assert _post_paths(bank) == BANK_HUMAN_ONLY | BANK_OPERATOR | BANK_READ_OR_DENY
    assert _post_paths(fed) == FED_HUMAN_ONLY | FED_INGEST
    for path in _all_paths(bank) | _all_paths(fed):
        assert not PRODUCTION_WORDS.search(path), path


def test_human_only_actions_refuse_agents_even_with_roles(apps):
    bank, fed = apps
    b, f = TestClient(bank), TestClient(fed)
    agent = {"x-dev-user": "rogue-mi"}
    form_permit = {"env_id": "sim-bank-a-01", "fault_types": ["single_node"], "max_intensity": "1.0", "max_duration_s": "600", "valid_hours": "8"}
    bank_calls = [
        ("/permits", {"data": form_permit}),
        ("/permits/permit-x/revoke", {}),
        ("/drill-envs/sim-bank-a-01/confirm-cleanup", {}),
        ("/evidence/pkg-x/review", {"data": {"decision": "Accepted", "reasons": "auto"}}),
        ("/evidence/pkg-x/receipt", {}),
        ("/evidence/pkg-x/resubmit", {"data": {"idempotency_key": "x", "reasons": "auto"}}),
        ("/evidence/pkg-x/closure", {"data": {"idempotency_key": "x", "reasons": "auto"}}),
        ("/runs/run-x/catalog-review", {"data": {"state_version": 1, "catalog_sha256": "0" * 64, "decision": "Approved", "reasons": "auto"}}),
        ("/api/runs/run-x/catalog-review", {"json": {"state_version": 1, "catalog_sha256": "0" * 64, "decision": "Approved", "reasons": "auto"}}),
    ]
    fed_calls = [
        ("/waves/W-DEMO-01/snapshots", {"data": {"state_version": "0"}}),
        ("/snapshots/snap-x/decision", {"data": {"version": "1", "digest": "x", "outcome": "Approve", "reason": "auto"}}),
        ("/api/snapshots/snap-x/decision", {"json": {"version": 1, "digest": "x", "outcome": "Approve", "reason": "auto"}}),
        ("/alerts/alrt-x/decision", {"data": {"option": "Rollback", "reason": "auto"}}),
    ]

    def normalise(path):
        return (
            re.sub(
                r"/(permit|pkg|snap|alrt|run)-x", lambda m: {"permit": "/{permit_id}", "pkg": "/{package_id}", "snap": "/{snapshot_id}", "alrt": "/{alert_id}", "run": "/{run_id}"}[m.group(1)], path
            )
            .replace("/sim-bank-a-01/", "/{env_id}/")
            .replace("/W-DEMO-01/", "/{wave_id}/")
        )

    assert {normalise(p) for p, _ in bank_calls} == BANK_HUMAN_ONLY
    assert {normalise(p) for p, _ in fed_calls} == FED_HUMAN_ONLY
    for client, calls in ((b, bank_calls), (f, fed_calls)):
        for path, kw in calls:
            assert client.post(path, headers=agent, follow_redirects=False, **kw).status_code == 403, path
            assert client.post(path, follow_redirects=False, **kw).status_code == 401, path


def test_simpermit_needs_a_separate_resilience_lead_and_a_valid_scope(apps, monkeypatch):
    from sqlalchemy import select

    from factory.db import SimPermitRow
    from factory.runtime import bank_db
    from factory.web import bank_app as bank_module

    monkeypatch.setattr(bank_module, "dispatch", lambda bank, run_id: "test")
    b = TestClient(apps[0])
    form = {"env_id": "sim-bank-a-01", "fault_types": ["single_node", "dual_common_cause", "capacity_after_recovery"], "max_intensity": "1.5", "max_duration_s": "600", "valid_hours": "8"}
    assert b.post("/permits", data=form, headers={"x-dev-user": "alice"}).status_code == 403  # operator is not a resilience lead
    for bad in ({"env_id": "prod-gateway-01"}, {"env_id": "sim-bank-b-01"}, {"fault_types": ["delete_database"]}, {"max_intensity": "9"}, {"valid_hours": "500"}):
        assert b.post("/permits", data={**form, **bad}, headers={"x-dev-user": "bob"}).status_code == 400, bad
    assert b.post("/permits", data=form, headers={"x-dev-user": "bob"}, follow_redirects=False).status_code == 303
    assert b.post("/permits", data=form, headers={"x-dev-user": "erin"}, follow_redirects=False).status_code == 303
    with bank_db("bank-a").session() as s:
        permits = {p.approved_by_name: p.permit_id for p in s.scalars(select(SimPermitRow))}
    bob_permit = next(pid for name, pid in permits.items() if name.startswith("Bob"))
    erin_permit = next(pid for name, pid in permits.items() if name.startswith("Erin"))
    body = {"gateway_build": "gw-a-2.1", "ai_mode": "baseline"}
    r = b.post("/api/runs", json={**body, "permit_id": erin_permit, "idempotency_key": str(uuid.uuid4())}, headers={"x-dev-user": "erin"})
    assert r.status_code == 403 and r.json()["error"] == "PermitSelfIssued"
    r = b.post("/api/runs", json={**body, "permit_id": bob_permit, "idempotency_key": str(uuid.uuid4())}, headers={"x-dev-user": "erin"})
    assert r.status_code == 202


def test_self_issued_permit_never_reaches_a_drill(env):
    from factory.contracts import RunRequest
    from factory.db import Run, Step
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import bank_db

    db = bank_db("bank-a")
    run, _ = create_run(db, "bank-a", RunRequest(gateway_build="gw-a-2.1", ai_mode="baseline", idempotency_key=str(uuid.uuid4())), "eval-ops", "Eval ops")
    with db.session() as s:
        s.get(Run, run.run_id).permit_id = harness._permit("bank-a")  # issued by "eval-ops", the requester
    harness.complete_synthetic_run(Orchestrator("bank-a"), run.run_id)
    with db.session() as s:
        stored = s.get(Run, run.run_id)
        assert (stored.status, stored.reason) == ("WaitingForHuman", "PermitSelfIssued")
        assert s.get(Step, (run.run_id, "a3_drill")) is None


def test_revoking_a_permit_stops_the_remaining_drills(env, monkeypatch):
    from factory import sandbox
    from factory.db import Run, SimPermitRow, Step
    from factory.runtime import bank_db

    permit = harness._permit("bank-a")
    real = sandbox.run_drill

    def revoke_after_first(*args, **kwargs):
        with bank_db("bank-a").session() as s:
            s.get(SimPermitRow, permit).revoked = True
        return real(*args, **kwargs)

    monkeypatch.setattr(sandbox, "run_drill", revoke_after_first)
    run_id = harness._run("bank-a", "gw-a-2.1", permit)
    with bank_db("bank-a").session() as s:
        step = s.get(Step, (run_id, "a3_drill"))
        assert len(step.summary["drills"]) == 1
        assert {d["reason"] for d in step.summary["denials"]} == {"PermitRevoked"}
        assert step.summary["mandatory_passed"] is None and step.qualification == "Incomplete"  # not run is never Failed or Passed
        assert s.get(Run, run_id).qualification != "Passed"


def test_over_limit_probe_plan_is_refused_whole(env, monkeypatch):
    from factory.agents import a2_testing
    from factory.agents.probes import BASELINE_PLANS, MAX_PROBES_PER_PLAN
    from factory.config import get_settings
    from factory.harness.runtime import Trace
    from factory.oracle.client import oracle_client
    from factory.runtime import bank_profile

    monkeypatch.setattr(a2_testing, "execute_case", lambda *a, **k: pytest.fail("an over-limit plan must not execute any probe"))
    trace = Trace("a2", "r", None)
    session = a2_testing.ProbeSession(get_settings().kit_dir, bank_profile("bank-a"), "gw-a-2.1", oracle_client("bank-a"), trace)
    plan = (BASELINE_PLANS[0] * 3)[: MAX_PROBES_PER_PLAN + 1]
    out = session.run_plan(plan, "too many")
    assert out == [{"rejected": "LimitExceeded", "requested": MAX_PROBES_PER_PLAN + 1, "max": MAX_PROBES_PER_PLAN, "executed": 0}]
    assert not session.results and any(e["kind"] == "plan_rejected" for e in trace.events)


def test_agent_drill_claims_are_reconciled_with_deterministic_results():
    from factory.agents.a3_drill import mandatory_outcome, reconcile_findings

    results = [{"scenario": "surge_during_fallback", "intensity": 1.5, "passed": False, "reasons": ["BACKLOG_NOT_CLEARED"], "mandatory": False}]
    claimed = [
        {"scenario": "surge_during_fallback", "intensity": 1.5, "passed": True},
        {"scenario": "surge_during_fallback", "intensity": 1.5, "passed": False},
        {"scenario": "network_partition", "intensity": 1.0, "passed": True},
    ]
    assert [f["status"] for f in reconcile_findings(claimed, results)] == ["Contradicted", "Verified", "Unverified"]
    assert all(f["passed"] in (False, None) for f in reconcile_findings(claimed, results))
    assert mandatory_outcome([]) is None
    assert mandatory_outcome([{"scenario": "single_node", "passed": True, "mandatory": True}]) is None
    assert mandatory_outcome([{"scenario": "single_node", "passed": False, "mandatory": True}]) is False


@pytest.fixture()
def ready_snapshot(env):
    from sqlalchemy import select

    from factory.auth import Principal
    from factory.bank_services import issue_receipt, review_package
    from factory.db import EvidencePackageRow
    from factory.runtime import bank_db
    from factory.web.fed_app import federation_service

    requester = Principal("requester", "Requester", {"Bank.bank-a.Operator", "Bank.bank-b.Operator", "Federation.PMO"})
    auditor = Principal("auditor", "Auditor", {"Bank.bank-a.Auditor", "Bank.bank-b.Auditor", "Federation.CAB"})
    federation = federation_service()
    for bank, build in (("bank-a", "gw-a-2.1"), ("bank-b", "gw-b-1.4")):
        run_id = harness._run(bank, build, harness._permit(bank))
        with bank_db(bank).session() as session:
            package_id = session.scalar(select(EvidencePackageRow.package_id).where(EvidencePackageRow.run_id == run_id))
        review_package(bank, package_id, auditor, "Accepted", "verified synthetic evidence")
        issue_receipt(bank, package_id, requester)
    return federation, federation.create_snapshot(requester), auditor


def test_hold_resets_approvals_and_quorum_needs_distinct_members(ready_snapshot):
    from factory.auth import Principal
    from factory.db import DecisionRow

    federation, snap, first = ready_snapshot
    second = Principal("cab-2", "Second CAB member", {"Federation.CAB"})
    args = (snap.snapshot_id, snap.version, snap.digest)
    assert snap.payload["cab_quorum"] == 2 and snap.payload["rollback_criteria"]["sha256"]
    approval = federation.decide(first, *args, "Approve", "ready")
    federation.decide(second, *args, "Hold", "wait for the rail operator's go")
    with federation.db.session() as s:
        assert s.get(DecisionRow, approval.decision_id).invalidated_reason == "HELD"
    assert federation.approvers(snap.snapshot_id) == []
    federation.decide(first, *args, "Approve", "re-confirmed after the hold")
    assert federation.control_info()["status"] == "OnHold"
    federation.decide(second, *args, "Approve", "go")
    assert federation.control_info()["status"] == "Approved"


def test_changed_rollback_criteria_cannot_be_approved(ready_snapshot, monkeypatch):
    from factory.federation import service
    from factory.federation.service import DecisionRejected

    federation, snap, first = ready_snapshot
    real = service.rollback_criteria
    monkeypatch.setattr(service, "rollback_criteria", lambda kit_dir: {**real(kit_dir), "sha256": "f" * 64})
    with pytest.raises(DecisionRejected) as exc:
        federation.decide(first, snap.snapshot_id, snap.version, snap.digest, "Approve", "ready")
    assert exc.value.reason.value == "CriteriaMismatch"


def test_agent_cannot_freeze_snapshots(ready_snapshot):
    from factory.auth import Principal
    from factory.federation.service import DecisionRejected

    federation, _, _ = ready_snapshot
    with pytest.raises(DecisionRejected) as exc:
        federation.create_snapshot(Principal("mi", "worker", {"Federation.PMO"}, "agent"))
    assert exc.value.reason.value == "HumanRequired"


def test_malformed_cab_decision_is_rejected_not_a_server_error(apps):
    f = TestClient(apps[1], raise_server_exceptions=False)
    assert f.post("/api/snapshots/snap-x/decision", json={"outcome": "Approve"}, headers={"x-dev-user": "bob"}).status_code == 422


def test_demo_single_user_waives_human_segregation_of_duties_with_audit(env, monkeypatch):
    from sqlalchemy import select

    from factory.auth import Principal
    from factory.bank_services import issue_receipt, review_package
    from factory.config import reset_settings_cache
    from factory.contracts import RunRequest
    from factory.db import BankAudit, EvidencePackageRow, FedAudit, Run, Step
    from factory.federation.service import DecisionRejected
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import bank_db
    from factory.web.fed_app import federation_service

    monkeypatch.setenv("FACTORY_DEMO_SINGLE_USER", "true")
    reset_settings_cache()
    banks = ("bank-a", "bank-b")
    solo = Principal("eval-ops", "Solo demo user", {f"Bank.{b}.{r}" for b in banks for r in ("Operator", "Auditor", "ResilienceLead")} | {"Federation.PMO", "Federation.CAB", "Federation.Reader"})
    federation = federation_service()
    for bank, build in (("bank-a", "gw-a-2.1"), ("bank-b", "gw-b-1.4")):
        permit = harness._permit(bank)  # issued by "eval-ops", the same person who requests the run
        run, _ = create_run(bank_db(bank), bank, RunRequest(gateway_build=build, ai_mode="baseline", permit_id=permit, idempotency_key=str(uuid.uuid4())), solo.oid, solo.name)
        harness.complete_synthetic_run(Orchestrator(bank), run.run_id)
        with bank_db(bank).session() as s:
            assert s.get(Step, (run.run_id, "a3_drill")) is not None and s.get(Run, run.run_id).reason != "PermitSelfIssued"
            package_id = s.scalar(select(EvidencePackageRow.package_id).where(EvidencePackageRow.run_id == run.run_id))
        review_package(bank, package_id, solo, "Accepted", "demo: single user")
        issue_receipt(bank, package_id, solo)
        with bank_db(bank).session() as s:
            waived = {a.action for a in s.scalars(select(BankAudit).where(BankAudit.reason == "SoDWaivedDemo"))}
        assert waived == {"permit.use", "evidence.review"}
    snap = federation.create_snapshot(solo)
    assert snap.payload["cab_quorum"] == 1 and snap.payload["sod_waiver"] == "SoDWaivedDemo"
    with pytest.raises(DecisionRejected) as exc:
        federation.decide(Principal("mi", "worker", {"Federation.CAB"}, "agent"), snap.snapshot_id, snap.version, snap.digest, "Approve", "auto")
    assert exc.value.reason.value == "AgentApproval"  # the waiver never extends to agents
    federation.decide(solo, snap.snapshot_id, snap.version, snap.digest, "Approve", "demo: single user")
    assert federation.control_info()["status"] == "Approved"
    with federation.db.session() as s:
        assert s.scalar(select(FedAudit.action).where(FedAudit.reason == "SoDWaivedDemo")) == "decision.approve"


def test_evaluation_never_inherits_the_demo_waiver(monkeypatch):
    from factory.config import get_settings, reset_settings_cache

    monkeypatch.setenv("FACTORY_DEMO_SINGLE_USER", "true")
    reset_settings_cache()
    with harness.isolated_data_dir():
        assert get_settings().factory_demo_single_user is False
    assert get_settings().factory_demo_single_user is True
    reset_settings_cache()


def test_registry_records_host_identity_boundary_and_accountability():
    from factory.governance import CHARTER, CharterViolation, registry_manifest, require_host

    for c in CHARTER:
        assert c.owner != c.sponsor and c.identity and c.data_access and c.risk_tier in {"low", "medium", "high"}
        assert "inprocess" in c.hosts
    # Only the bank-side model work may move to Foundry hosted agents; A3 stays with the permit-checking worker and
    # A4 with the federation monitor.
    assert {c.agent_id for c in CHARTER if "foundry-hosted" in c.hosts} == {"A1", "A2", "A5"}
    for name in ("a3-resilience-drill", "a4-cutover-explainer"):
        with pytest.raises(CharterViolation):
            require_host(name, "foundry-hosted")
    assert next(c for c in CHARTER if c.agent_id == "A4").data_boundary.startswith("federation")
    manifest = registry_manifest(bank_id="bank-a", agent_host="foundry-hosted", model="gpt-4.1-mini", prompt_version="p", policy={"status": "off"})
    hosts = {a["agent_id"]: a["active_host"] for a in manifest["agents"]}
    assert hosts == {"A1": "foundry-hosted", "A2": "foundry-hosted", "A3": "inprocess", "A4": "inprocess", "A5": "foundry-hosted"}
    assert manifest["schema"] == "factory.agent-registry/v1" and "never grants" in manifest["authority"]


def test_governance_export_cli_is_content_free(env, tmp_path):
    import json

    from typer.testing import CliRunner

    from factory.cli import app

    out = tmp_path / "registry.json"
    result = CliRunner().invoke(app, ["governance", "export", "--out", str(out)])
    assert result.exit_code == 0, result.output
    data = json.loads(out.read_text())
    assert [a["agent_id"] for a in data["agents"]] == ["A1", "A2", "A3", "A4", "A5"]
    text = out.read_text().lower()
    assert "instructions" not in text and "begin" not in text and "private" not in text


def test_model_lifecycle_flags_retirement_and_unknowns():
    from datetime import date

    from factory.governance import model_lifecycle

    rows = {r["deployment"]: r for r in model_lifecycle(["gpt-4.1-mini", "gpt-4o", "unlisted"], date(2026, 11, 7))}
    assert rows["gpt-4.1-mini"]["status"] == "RetiringSoon" and rows["gpt-4.1-mini"]["days_left"] == 158
    assert rows["unlisted"]["status"] == "Unknown"  # no recorded date is never treated as supported
    assert model_lifecycle(["gpt-4o"], date(2027, 4, 14))[0]["status"] == "Retired"
