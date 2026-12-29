"""ACA Sandboxes as the simulation boundary (ADR-I09), offline. A fake backend stands in for the preview service: it
records the requested egress policy and runs the real ``factory sim`` CLI in-process as the sandbox would."""

from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from factory.cli import app
from factory.config import reset_settings_cache
from factory.contracts import Reason
from factory.eval import harness
from factory.harness.runtime import Trace
from factory.sandbox import CASES_PATH, DENY_ALL_EGRESS, EGRESS_POLICY_SHA256, AcaSandboxBoundary, LocalBoundary, SandboxError


class FakeSandbox:
    def __init__(self, backend: FakeBackend, sid: str) -> None:
        self.backend, self.id = backend, sid
        self.files: dict[str, str] = {}

    def exec(self, command: str) -> tuple[int, str, str]:
        args = shlex.split(command)
        assert args[0] == "factory"
        self.backend.commands.append(args[1:3])
        if self.backend.tamper:
            return 0, json.dumps({"passed": True, "reasons": []}), ""
        local = []
        for a in args[1:]:
            if a in self.files:
                path = self.backend.tmp / f"{self.id}.json"
                path.write_text(self.files[a])
                a = str(path)
            local.append(a)
        result = CliRunner().invoke(app, local)
        return result.exit_code, result.output, ""

    def write_file(self, path: str, content: str) -> None:
        self.files[path] = content

    def egress_denied(self) -> int | None:
        return 0

    def delete(self) -> None:
        if self.backend.fail_delete:
            raise RuntimeError("delete failed")
        self.backend.deleted.append(self.id)


class FakeBackend:
    def __init__(self, tmp: Path, *, fail_create: bool = False, fail_delete: bool = False, tamper: bool = False) -> None:
        self.tmp, self.fail_create, self.fail_delete, self.tamper = tmp, fail_create, fail_delete, tamper
        self.created: list[dict[str, Any]] = []
        self.deleted: list[str] = []
        self.commands: list[list[str]] = []

    def create(self, *, disk_image: str, labels: dict[str, str], tier: str, egress: dict[str, Any]) -> FakeSandbox:
        if self.fail_create:
            raise RuntimeError("quota")
        self.created.append({"disk_image": disk_image, "labels": labels, "tier": tier, "egress": egress})
        return FakeSandbox(self, f"sbx-{len(self.created)}")


IMAGE = "crfactory.azurecr.io/app@sha256:" + "0" * 64


def _run_with(backend: FakeBackend, permit: str | None = None) -> str:
    from factory.contracts import RunRequest
    from factory.orchestrator import Orchestrator, create_run
    from factory.runtime import bank_db

    run, _ = create_run(
        bank_db("bank-a"), "bank-a", RunRequest(gateway_build="gw-a-2.1", ai_mode="baseline", permit_id=permit or harness._permit("bank-a"), idempotency_key="sbx"), "requester", "Requester"
    )
    harness.complete_synthetic_run(Orchestrator("bank-a", boundary=AcaSandboxBoundary(backend, disk_image=IMAGE)), run.run_id)
    return run.run_id


def _steps(run_id: str) -> dict[str, Any]:
    from sqlalchemy import select

    from factory.db import Run, Step
    from factory.runtime import bank_db

    with bank_db("bank-a").session() as s:
        out = {st.step: (st.qualification, st.summary) for st in s.scalars(select(Step).where(Step.run_id == run_id))}
        out["_run"] = s.get(Run, run_id).qualification
        return out


def test_sandbox_run_matches_the_local_run_and_records_boundary_evidence(env, tmp_path):
    backend = FakeBackend(tmp_path)
    sandboxed = _steps(_run_with(backend))
    local = _steps(harness._run("bank-a", "gw-a-2.1", harness._permit("bank-a")))
    for step in ("a2_mandatory", "a2_adaptive", "a3_drill"):
        assert sandboxed[step][0] == local[step][0]
    assert sandboxed["a2_mandatory"][1]["failed"] == local["a2_mandatory"][1]["failed"]
    assert sandboxed["_run"] == local["_run"]
    # every sandbox: pinned image, deny-all egress with full inspection, labelled with the run, deleted afterwards
    assert backend.created and all(c["disk_image"] == IMAGE and c["egress"] == DENY_ALL_EGRESS for c in backend.created)
    assert DENY_ALL_EGRESS["default_action"] == "Deny" and DENY_ALL_EGRESS["traffic_inspection"] == "Full" and not DENY_ALL_EGRESS["rules"]
    assert sorted(backend.deleted) == sorted(f"sbx-{i}" for i in range(1, len(backend.created) + 1))
    assert {tuple(c) for c in backend.commands} >= {("sim", "drill"), ("sim", "run-cases")}
    from factory.runtime import artifact_store

    run_id = next(c["labels"]["factory-run"] for c in backend.created)
    drills = json.loads(artifact_store("bank-a").get("runs", f"{run_id}/drill_results.json"))["drills"]
    boundary = drills[0]["boundary"]
    assert boundary["kind"] == "aca-sandbox" and boundary["egress_policy_sha256"] == EGRESS_POLICY_SHA256 and boundary["cleanup"] == "deleted"


def test_no_sandbox_is_created_without_a_valid_permit(env, tmp_path):
    from factory.agents.a3_drill import DrillSession
    from factory.runtime import bank_profile

    backend = FakeBackend(tmp_path)
    session = DrillSession(bank_profile("bank-a"), None, {"dirty": False}, Trace("a3", "r", None), boundary=AcaSandboxBoundary(backend, disk_image=IMAGE))
    out = session.run("single_node", 1.0, mandatory=True)
    assert out["denied"]["reason"] == Reason.PERMIT_INVALID.value and backend.created == []


def test_unavailable_sandbox_leaves_steps_incomplete_never_passed(env, tmp_path):
    steps = _steps(_run_with(FakeBackend(tmp_path, fail_create=True)))
    assert steps["a2_mandatory"][0] == "Incomplete" and steps["a2_mandatory"][1]["reason"] == Reason.SANDBOX_UNAVAILABLE.value
    assert steps["a3_drill"][0] == "Incomplete" and steps["a3_drill"][1]["mandatory_passed"] is None
    assert {d["reason"] for d in steps["a3_drill"][1]["denials"]} == {Reason.SANDBOX_UNAVAILABLE.value}
    assert steps["_run"] != "Passed"


def test_undeleted_sandbox_marks_the_environment_dirty(env, tmp_path):
    steps = _steps(_run_with(FakeBackend(tmp_path, fail_delete=True)))
    summary = steps["a3_drill"][1]
    assert summary["env_dirty"] is True
    assert len(summary["drills"]) == 1 and {d["reason"] for d in summary["denials"]} == {Reason.ENV_DIRTY.value}  # blocks the next drill


def test_a_tampered_drill_result_fails_the_drill(env, tmp_path):
    from factory.runtime import bank_profile

    boundary = AcaSandboxBoundary(FakeBackend(tmp_path, tamper=True), disk_image=IMAGE)
    result, cleaned = boundary.drill(bank_profile("bank-a"), "single_node", 1.0, {})
    assert cleaned and result["passed"] is False and "BOUNDARY_RESULT_MISMATCH" in result["reasons"]
    with pytest.raises(SandboxError):
        boundary.run_cases([{"case_id": "c1"}], "gw-a-2.1", "JPY", {})  # observation count/shape mismatch


def test_local_boundary_is_the_default_and_preflight_requires_sandbox_config(env, monkeypatch):
    from factory.config import get_settings
    from factory.orchestrator import Orchestrator, check_configuration

    assert get_settings().drill_host == "local" and Orchestrator("bank-a")._simulation() is None
    assert isinstance(LocalBoundary(), LocalBoundary)
    monkeypatch.setenv("DRILL_HOST", "aca-sandbox")
    reset_settings_cache()
    try:
        assert any("SANDBOX_GROUP_ID" in p for p in check_configuration("bank-a", None))
    finally:
        monkeypatch.delenv("DRILL_HOST")
        reset_settings_cache()


def test_sim_cli_is_deterministic_and_has_no_side_inputs(tmp_path):
    first = CliRunner().invoke(app, ["sim", "drill", "single_node", "--failover-s", "20", "--secondary-tps", "80", "--fallback-tps", "40"])
    second = CliRunner().invoke(app, ["sim", "drill", "single_node", "--failover-s", "20", "--secondary-tps", "80", "--fallback-tps", "40"])
    assert first.exit_code == 0 and first.output == second.output
    assert CliRunner().invoke(app, ["sim", "drill", "rm -rf /", "--failover-s", "1", "--secondary-tps", "1", "--fallback-tps", "1"]).exit_code != 0
    assert CASES_PATH.startswith("/tmp/")
