"""Run state graph (PRD 14.1.5) with committed steps, outbox, idempotency, leases and stop injection (US-19).

Execution status (Queued/Running/WaitingForHuman/Completed/...) is kept apart from qualification
(Unknown/Passed/Failed/Incomplete). Each step writes its artifact to a deterministic path, then commits the step
row, the run update and the outbox event in one transaction. On restart, committed steps are skipped.
"""

from __future__ import annotations

import asyncio
import fnmatch
import json
import os
import socket
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from factory import obs
from factory.agents.a1_understanding import AssetIndex, deterministic_layer, finalize_catalog, run_a1
from factory.agents.a2_testing import replay_a2, run_a2, run_mandatory
from factory.agents.a3_drill import run_a3
from factory.canonical import as_utc, canonical_json, digest, new_id, sha256_hex, utcnow
from factory.config import get_settings
from factory.contracts import ALLOWED_TRANSITIONS, TERMINAL_RUN_STATUSES, EvidenceManifest, Qualification, Reason, RunRequest, RunStatus, SimPermit
from factory.db import BankAudit, CatalogReviewRow, Database, DrillEnv, EvidencePackageRow, Outbox, Run, SimPermitRow, Step
from factory.evidence import build_manifest, check_narrative, draft_claims_llm, load_envelope, seal, verify_package
from factory.harness.config import HarnessBundle, HarnessConfigError, load_bundle, restore_bundle
from factory.harness.installation import runtime_binary
from factory.harness.models import AzureModel
from factory.harness.runtime import Budget, Trace
from factory.kit.manifest import verify_kit
from factory.oracle.client import oracle_client
from factory.policy import PolicyError, active_policy, policy_problem, policy_summary
from factory.runtime import artifact_store, bank_db, bank_profile, deployment_profile, evidence_signer, evidence_trust, kit_trust
from factory.sandbox import SandboxError

LEASE = timedelta(minutes=15)
RUN_TTL = timedelta(hours=6)
STEPS = ["preflight", "a1_understanding", "a2_mandatory", "a2_adaptive", "a3_drill", "a5_evidence", "finalize"]
RUN_STEPS = {
    "bank-regression": STEPS,
    "understanding-only": ["preflight", "a1_understanding", "finalize"],
    "drill-only": ["preflight", "a3_drill", "finalize"],
}
RUNS_CONTAINER = "runs"


class InjectedStop(SystemExit):
    """Simulated process death used by NFR-08 stop-injection tests."""


class IdempotencyConflict(ValueError):
    pass


class PermitSelfIssued(ValueError):
    """A SimPermit must be issued by a different human than the run requester (L3 'pre-approved scope')."""


def _permit_issued_by(db: Database, permit_id: str | None) -> str | None:
    if not permit_id:
        return None
    with db.session() as s:
        row = s.get(SimPermitRow, permit_id)
        return row.approved_by if row is not None else None


def _refuse_self_issued_permit(db: Database, permit_id: str | None, requester: str, target: str) -> None:
    if permit_id and _permit_issued_by(db, permit_id) == requester:
        if get_settings().factory_demo_single_user:
            with db.session() as s:
                s.add(BankAudit(actor=requester, actor_type="user", action="permit.use", target=target, outcome="waived", reason=Reason.SOD_WAIVED_DEMO.value))
            obs.event("security.sod_waived", action="permit.use")
            return
        with db.session() as s:
            s.add(BankAudit(actor=requester, actor_type="user", action="permit.use", target=target, outcome="rejected", reason=Reason.PERMIT_SELF_ISSUED.value))
        obs.event("security.denied", action="permit.use", reason=Reason.PERMIT_SELF_ISSUED.value)
        raise PermitSelfIssued(f"{Reason.PERMIT_SELF_ISSUED.value}: the SimPermit was issued by the run requester; a different resilience lead must issue it")


# ---------------------------------------------------------------- creation


def create_run(db: Database, bank_id: str, req: RunRequest, principal_id: str, principal_name: str) -> tuple[Run, bool]:
    """Returns (run, created). Same key + same body -> same run; same key + different body -> conflict."""
    if req.run_type not in RUN_STEPS:
        raise ValueError(f"unsupported run type: {req.run_type}")
    body_digest = digest(req.model_dump(exclude={"idempotency_key"}))
    with db.session() as s:
        existing = s.scalar(select(Run).where(Run.idempotency_key == req.idempotency_key))
    if existing is None:
        _refuse_self_issued_permit(db, req.permit_id, principal_id, f"run-request:{req.idempotency_key}"[:120])
    with db.session() as s:
        existing = s.scalar(select(Run).where(Run.idempotency_key == req.idempotency_key))
        if existing:
            if existing.request_digest != body_digest or existing.bank_scope != bank_id:
                raise IdempotencyConflict(Reason.IDEMPOTENCY_CONFLICT.value)
            return existing, False
        profile = bank_profile(bank_id)
        build = req.gateway_build or profile.gateway_build
        if build not in profile.available_gateway_builds:
            raise ValueError("gateway build not available for this bank")
        now = utcnow()
        bundle = load_bundle(bank_id, model=req.model if req.ai_mode != "baseline" else None)
        if req.expected_harness_sha256 is not None and req.expected_harness_sha256 != bundle.sha256:
            raise HarnessConfigError("HarnessMismatch: caller and worker configuration differ")
        run = Run(
            run_id=new_id("run"),
            bank_scope=bank_id,
            run_type=req.run_type,
            status=RunStatus.QUEUED.value,
            qualification=Qualification.UNKNOWN.value,
            gateway_build=build,
            profile_version=profile.profile_version,
            profile_snapshot=profile.model_dump(mode="json"),
            ai_mode=req.ai_mode,
            model=bundle.agent("a2-conversion-testing").model if req.ai_mode != "baseline" else None,
            prompt_version=bundle.prompt_version,
            harness_sha256=bundle.sha256,
            harness_snapshot=bundle.model_dump(mode="json"),
            permit_id=req.permit_id,
            requested_by=principal_id,
            requested_by_name=principal_name,
            idempotency_key=req.idempotency_key,
            request_digest=body_digest,
            correlation_id=new_id("corr"),
            created_at=now,
            updated_at=now,
            expires_at=now + RUN_TTL,
        )
        s.add(run)
        s.add(Outbox(event_id=f"{run.run_id}:created", topic="run.created", payload={"run_id": run.run_id}))
        s.add(BankAudit(actor=principal_id, actor_type="user", action="run.create", target=run.run_id, outcome="ok", correlation_id=run.correlation_id))
    obs.event("run.state_changed", run_id=run.run_id, bank=bank_id, status=run.status, correlation_id=run.correlation_id)
    return run, True


def transition(
    db: Database, run_id: str, to: RunStatus, *, reason: str | None = None, detail: str | None = None, qualification: Qualification | None = None, expected_version: int | None = None
) -> bool:
    with db.session() as s:
        run = s.get(Run, run_id)
        if run is None:
            return False
        current = RunStatus(run.status)
        if current in TERMINAL_RUN_STATUSES or to not in ALLOWED_TRANSITIONS.get(current, set()):
            return False
        if expected_version is not None and run.state_version != expected_version:
            return False
        run.status = to.value
        run.state_version += 1
        run.updated_at = utcnow()
        if to == RunStatus.RUNNING and current == RunStatus.WAITING_FOR_HUMAN:
            run.reason = None
            run.reason_detail = None
        if reason:
            run.reason = reason
        if detail:
            run.reason_detail = detail[:2000]
        if qualification:
            run.qualification = qualification.value
        s.add(Outbox(event_id=f"{run_id}:status:{run.state_version}", topic="run.status", payload={"run_id": run_id, "status": to.value, "reason": reason}))
    obs.event("run.state_changed", run_id=run_id, status=to.value, reason=reason)
    return True


def cancel_run(db: Database, run_id: str, actor: str) -> bool:
    ok = transition(db, run_id, RunStatus.CANCELLED, reason="CancelledByUser")
    with db.session() as s:
        s.add(BankAudit(actor=actor, actor_type="user", action="run.cancel", target=run_id, outcome="ok" if ok else "rejected"))
    return ok


# ---------------------------------------------------------------- execution


class Orchestrator:
    def __init__(self, bank_id: str, *, client_factory: Callable[[str], Any] | None = None, owner: str | None = None, hosted_runner: Any | None = None, boundary: Any | None = None) -> None:
        self.bank_id = bank_id
        self.hosted_runner = hosted_runner
        self.boundary = boundary  # simulation boundary override (tests); otherwise chosen by DRILL_HOST
        self.db = bank_db(bank_id)
        self.store = artifact_store(bank_id)
        self.settings = get_settings()
        self.owner = owner or f"{socket.gethostname()}:{os.getpid()}"
        self.client_factory = client_factory

    # -- leases

    def acquire_lease(self, run_id: str) -> bool:
        now = utcnow()
        with self.db.session() as s:
            res = s.execute(
                update(Run)
                .where(Run.run_id == run_id)
                .where((Run.lease_until.is_(None)) | (Run.lease_until < now) | (Run.lease_owner == self.owner))
                .values(lease_owner=self.owner, lease_until=now + LEASE, attempts=Run.attempts + 1)
            )
            return bool(getattr(res, "rowcount", 0))

    def release_lease(self, run_id: str) -> None:
        with self.db.session() as s:
            s.execute(update(Run).where(Run.run_id == run_id, Run.lease_owner == self.owner).values(lease_owner=None, lease_until=None))

    # -- helpers

    def _run(self, run_id: str) -> Run:
        with self.db.session() as s:
            run = s.get(Run, run_id)
            assert run is not None
            s.expunge(run)
            return run

    def _committed(self, run_id: str) -> dict[str, Step]:
        with self.db.session() as s:
            rows = s.scalars(select(Step).where(Step.run_id == run_id, Step.status == "Committed")).all()
            for r in rows:
                s.expunge(r)
            return {r.step: r for r in rows}

    def _artifact(self, run_id: str, name: str, data: Any) -> tuple[str, str]:
        path = f"{run_id}/{name}.json"
        sha = self.store.put(RUNS_CONTAINER, path, canonical_json(data))
        return path, sha

    def _load(self, step: Step) -> Any:
        assert step.artifact_path
        return json.loads(self.store.get(RUNS_CONTAINER, step.artifact_path))

    def _inject(self, point: str, step: str) -> None:
        spec = self.settings.fault_inject
        if spec and fnmatch.fnmatch(f"{point}:{step}", spec):
            obs.event("run.fault_injected", point=point, step=step)
            raise InjectedStop(f"injected stop {point}:{step}")

    def _commit(
        self,
        run_id: str,
        step: str,
        *,
        qualification: Qualification,
        summary: dict[str, Any],
        artifact: tuple[str, str] | None,
        run_updates: dict[str, Any] | None = None,
        package: EvidencePackageRow | None = None,
    ) -> None:
        self._inject("before_commit", step)
        with self.db.session() as s:
            if s.get(Step, (run_id, step)) is not None:
                return  # already committed by a previous attempt: never commit twice
            if package is not None:
                s.add(package)
            s.add(
                Step(
                    run_id=run_id,
                    step=step,
                    status="Committed",
                    qualification=qualification.value,
                    committed_at=utcnow(),
                    artifact_path=artifact[0] if artifact else None,
                    artifact_sha256=artifact[1] if artifact else None,
                    summary=summary,
                )
            )
            run = s.get(Run, run_id)
            assert run is not None
            run.updated_at = utcnow()
            run.lease_until = utcnow() + LEASE
            for k, v in (run_updates or {}).items():
                setattr(run, k, v)
            s.add(Outbox(event_id=f"{run_id}:{step}:committed", topic="run.step", payload={"run_id": run_id, "step": step, "qualification": qualification.value}))
        obs.event("run.step_committed", run_id=run_id, step=step, qualification=qualification.value)
        self._inject("after_commit", step)

    def _bundle(self, run: Run) -> HarnessBundle:
        if run.harness_snapshot is None or run.harness_sha256 is None:
            raise HarnessConfigError("run has no trusted harness snapshot; create a new run")
        return restore_bundle(run.harness_snapshot, run.harness_sha256, self.bank_id)

    def _trace(self, run: Run, role: str) -> Trace:
        bundle = self._bundle(run)
        return Trace(role.split("-")[0], run.run_id, bundle.agent(role).model if run.ai_mode != "baseline" else None, bundle=bundle)

    def _client(self, run: Run, role: str) -> Any | None:
        if run.ai_mode == "baseline":
            return None
        if self.client_factory is not None:
            return self.client_factory(self._bundle(run).agent(role).model)
        if self.settings.aoai_endpoint:
            return AzureModel()
        return None

    def _simulation(self) -> Any | None:
        """None = in-process twin and converter (default); otherwise the ACA sandbox boundary (ADR-I09)."""
        if self.boundary is None and self.settings.drill_host == "aca-sandbox":
            from factory.sandbox import simulation_boundary

            self.boundary = simulation_boundary(self.settings)
        return self.boundary

    def _hosted(self, run: Run) -> bool:
        """A1/A2/A5 model work runs as Foundry hosted agents (ADR-I08) only when opted in and the run uses a model."""
        return self.settings.agent_host == "foundry-hosted" and run.ai_mode != "baseline"

    async def _invoke_hosted(self, role: str, run: Run, budget: Budget, trace: Trace, inputs: dict[str, Any]) -> Any | None:
        from factory.governance import require_host
        from factory.hosted.runner import HostedAgentRunner, invoke_hosted

        require_host(role, "foundry-hosted")
        bundle = self._bundle(run)
        policy = bundle.policy()
        runner = self.hosted_runner or HostedAgentRunner(self.bank_id)
        return await invoke_hosted(
            runner, role, run_id=run.run_id, bank_id=self.bank_id, model=bundle.agent(role).model, budget=budget, trace=trace, inputs=inputs, policy_sha256=policy.digest if policy else None
        )

    def _usage_totals(self, run_id: str) -> dict[str, int]:
        committed = self._committed(run_id)
        persisted = self._run(run_id).usage or {}
        return {
            key: max(int(persisted.get(key, 0)), sum(int(((step.summary or {}).get("budget") or {}).get(key, 0)) for step in committed.values()))
            for key in ("plans", "llm_calls", "tokens", "input_tokens", "output_tokens")
        }

    def _budget(self, run: Run, role: str) -> Budget:
        used = self._usage_totals(run.run_id)
        bundle = self._bundle(run)
        limits = bundle.limits
        role_limits = bundle.agent(role).limits
        roles = (self._run(run.run_id).usage or {}).get("roles", {})
        role_used = roles.get(role, {})
        budget = Budget(
            max_plans=max(0, min(limits.max_plans - used["plans"], role_limits.max_plans - role_used.get("plans", 0))),
            max_llm_calls=max(0, min(limits.max_llm_calls - used["llm_calls"], role_limits.max_llm_calls - role_used.get("llm_calls", 0))),
            max_tokens=max(0, min(limits.max_tokens - used["tokens"], role_limits.max_tokens - role_used.get("tokens", 0))),
        )

        def persist(current: Budget) -> None:
            with self.db.session() as session:
                stored = session.get(Run, run.run_id)
                if stored is None or stored.lease_owner != self.owner or RunStatus(stored.status) in TERMINAL_RUN_STATUSES:
                    raise PermissionError("run no longer owned by this worker")
                stored.usage = {
                    **{key: used[key] + int(getattr(current, key)) for key in used},
                    "roles": {**roles, role: {key: int(role_used.get(key, 0)) + int(getattr(current, key)) for key in used}},
                }

        budget.on_update = persist
        return budget

    # -- main entry

    def process(self, run_id: str) -> RunStatus:
        run = self._run(run_id)
        if RunStatus(run.status) in TERMINAL_RUN_STATUSES:
            return RunStatus(run.status)
        if as_utc(run.expires_at) < utcnow():
            transition(self.db, run_id, RunStatus.EXPIRED, reason="RunExpired")
            return RunStatus.EXPIRED
        if not self.acquire_lease(run_id):
            obs.event("run.lease_held", run_id=run_id)
            return RunStatus(run.status)
        try:
            if run.status in (RunStatus.QUEUED.value, RunStatus.WAITING_FOR_HUMAN.value):
                transition(self.db, run_id, RunStatus.RUNNING)
            # Lineage root: run -> step -> invoke_agent -> chat / execute_tool (content-free attributes only).
            with obs.tracer.start_as_current_span(
                "factory.run", attributes={"factory.run_id": run_id, "factory.bank_id": self.bank_id, "factory.ai_mode": run.ai_mode or "", "factory.model": run.model or ""}
            ) as span:
                status = asyncio.run(self._execute(run_id))
                span.set_attribute("factory.run.status", status.value)
                return status
        finally:
            self.release_lease(run_id)

    async def _execute(self, run_id: str) -> RunStatus:
        start = utcnow()
        usage: dict[str, Any] = {}
        try:
            self._bundle(self._run(run_id))
        except HarnessConfigError as exc:
            transition(self.db, run_id, RunStatus.FAILED, reason=Reason.BLOCKED_CONFIGURATION.value, detail=str(exc), qualification=Qualification.INCOMPLETE)
            obs.event("security.denied", action="harness.restore", run_id=run_id, reason=Reason.BLOCKED_CONFIGURATION.value)
            return RunStatus.FAILED
        for step in RUN_STEPS[self._run(run_id).run_type]:
            run = self._run(run_id)
            if RunStatus(run.status) in TERMINAL_RUN_STATUSES:
                return RunStatus(run.status)
            committed = self._committed(run_id).get(step)
            if committed is not None:
                # The worker may die after committing a refusal but before marking the run failed.
                if step == "preflight" and committed.qualification != Qualification.PASSED.value:
                    summary = committed.summary or {}
                    problems = summary.get("configuration_problems")
                    kit = summary.get("kit") or {}
                    reason = Reason.BLOCKED_CONFIGURATION.value if problems else kit.get("reason") or Reason.KIT_REJECTED.value
                    transition(self.db, run_id, RunStatus.FAILED, reason=reason, detail="; ".join(problems) if problems else kit.get("detail"), qualification=Qualification.INCOMPLETE)
                    return RunStatus.FAILED
                continue
            if run.profile_snapshot is None or digest(bank_profile(self.bank_id).model_dump(mode="json")) != digest(run.profile_snapshot):
                transition(self.db, run_id, RunStatus.FAILED, reason=Reason.STALE_VERSION.value, qualification=Qualification.INCOMPLETE)
                obs.event("security.denied", action="profile.restore", run_id=run_id, reason=Reason.STALE_VERSION.value)
                return RunStatus.FAILED
            if run.kit_digest is not None:
                current_kit = verify_kit(self.settings.kit_dir, kit_trust())
                if not current_kit.ok or current_kit.kit_digest != run.kit_digest:
                    transition(self.db, run_id, RunStatus.FAILED, reason=Reason.KIT_REJECTED.value, qualification=Qualification.INCOMPLETE)
                    obs.event("security.denied", action="kit.restore", run_id=run_id, reason=Reason.KIT_REJECTED.value)
                    return RunStatus.FAILED
            with obs.tracer.start_as_current_span(f"factory.step {step}", attributes={"factory.run_id": run_id, "factory.bank_id": self.bank_id, "factory.step": step}):
                outcome = await getattr(self, f"_step_{step}")(run, usage)
            if outcome is not None:
                return outcome
        finalized = self._committed(run_id).get("finalize")
        if finalized is not None:
            transition(self.db, run_id, RunStatus.COMPLETED, qualification=Qualification(finalized.qualification))
        obs.run_duration.record((utcnow() - start).total_seconds(), {"bank": self.bank_id})
        return RunStatus(self._run(run_id).status)

    # -- steps

    async def _step_preflight(self, run: Run, usage: dict[str, Any]) -> RunStatus | None:
        bundle = self._bundle(run)
        problems = check_configuration(self.bank_id, run.model if run.ai_mode != "baseline" else None, bundle=bundle)
        if run.ai_mode != "baseline" and self.client_factory is None and not self._hosted(run) and not self.settings.aoai_endpoint:
            problems.append("model endpoint is not configured; explicitly choose baseline for a no-AI run")
        kit = verify_kit(self.settings.kit_dir, kit_trust())
        record = {"configuration_problems": problems, "kit": kit.__dict__ | {"reason": kit.reason.value if kit.reason else None}, "harness": bundle.ref()}
        art = self._artifact(run.run_id, "kit_verification", record)
        if problems:
            self._commit(run.run_id, "preflight", qualification=Qualification.INCOMPLETE, summary=record, artifact=art)
            transition(self.db, run.run_id, RunStatus.FAILED, reason=Reason.BLOCKED_CONFIGURATION.value, detail="; ".join(problems), qualification=Qualification.INCOMPLETE)
            obs.event("security.denied", action="run.preflight", run_id=run.run_id, reason=Reason.BLOCKED_CONFIGURATION.value)
            return RunStatus.FAILED
        if not kit.ok:
            self._commit(run.run_id, "preflight", qualification=Qualification.INCOMPLETE, summary=record, artifact=art)
            transition(self.db, run.run_id, RunStatus.FAILED, reason=(kit.reason or Reason.KIT_REJECTED).value, detail=kit.detail, qualification=Qualification.INCOMPLETE)
            obs.event("security.denied", action="kit.verify", run_id=run.run_id, reason=(kit.reason or Reason.KIT_REJECTED).value)
            return RunStatus.FAILED
        self._commit(
            run.run_id,
            "preflight",
            qualification=Qualification.PASSED,
            summary={"kit_version": kit.kit_version, "builder": kit.builder, "harness": bundle.ref()},
            artifact=art,
            run_updates={"kit_version": kit.kit_version, "kit_digest": kit.kit_digest},
        )
        return None

    async def _step_a1_understanding(self, run: Run, usage: dict[str, Any]) -> RunStatus | None:
        budget, trace = self._budget(run, "a1-understanding"), self._trace(run, "a1-understanding")
        idx = AssetIndex.load(self.settings.synthetic_dir / "legacy-gateway")
        if self._hosted(run):
            graph, claims = deterministic_layer(idx, trace)
            hosted = await self._invoke_hosted("a1-understanding", run, budget, trace, {"asset_set": "legacy-gateway"})
            stop = f"stopped:{Reason.HOSTED_AGENT_FAILED.value}" if hosted is None else str(hosted.output["stop_reason"])[:120]
            drafted = [] if hosted is None else [{**c, "origin": "llm"} for c in hosted.output["claims"] if isinstance(c, dict)]
            catalog = finalize_catalog(idx, graph, claims + drafted, stop, trace)  # statuses re-verified here, never trusted
        else:
            catalog = await run_a1(idx, self._client(run, "a1-understanding"), budget, trace)
        catalog["trace"] = trace.events
        catalog["budget"] = budget.snapshot()
        catalog["source_sha256"] = digest(idx.files)
        catalog["profile_version"] = run.profile_version
        art = self._artifact(run.run_id, "catalog", catalog)
        verified = sum(c["status"] == "Verified" for c in catalog["claims"])
        self._commit(
            run.run_id,
            "a1_understanding",
            qualification=Qualification.UNKNOWN,
            summary={
                "claims": len(catalog["claims"]),
                "verified": verified,
                "unresolved": len(catalog["graph"]["unresolved"]),
                "injection_findings": len(catalog["graph"]["injection_findings"]),
                "stop_reason": catalog["stop_reason"],
                "budget": budget.snapshot(),
                **self._policy_fields(trace),
            },
            artifact=art,
        )
        return None

    async def _step_a2_mandatory(self, run: Run, usage: dict[str, Any]) -> RunStatus | None:
        with self.db.session() as s:
            review = s.get(CatalogReviewRow, run.baseline_review_id) if run.baseline_review_id else None
            catalog_step = s.get(Step, (run.run_id, "a1_understanding"))
        if review is None or review.decision != "Approved" or catalog_step is None:
            transition(
                self.db,
                run.run_id,
                RunStatus.WAITING_FOR_HUMAN,
                reason="CatalogReviewRequired",
                detail="A LegacyExpert must confirm the fixed catalog version before testing; then an operator resumes the run.",
            )
            return RunStatus.WAITING_FOR_HUMAN
        if not catalog_step.artifact_path:
            transition(self.db, run.run_id, RunStatus.FAILED, reason=Reason.MISSING_ARTIFACT.value, qualification=Qualification.INCOMPLETE)
            return RunStatus.FAILED
        catalog = self._load(catalog_step)
        if (
            review.run_id != run.run_id
            or review.catalog_sha256 != catalog_step.artifact_sha256
            or digest(AssetIndex.load(self.settings.synthetic_dir / "legacy-gateway").files) != catalog["source_sha256"]
            or sha256_hex(self.store.get("runs", catalog_step.artifact_path)) != review.catalog_sha256
            or sha256_hex(self.store.get("runs", review.artifact_path)) != review.artifact_sha256
        ):
            transition(self.db, run.run_id, RunStatus.FAILED, reason=Reason.STALE_VERSION.value, qualification=Qualification.INCOMPLETE)
            return RunStatus.FAILED
        profile = bank_profile(self.bank_id)
        oracle = oracle_client(self.bank_id)
        try:
            result = run_mandatory(self.settings.kit_dir, profile, run.gateway_build or profile.gateway_build, oracle, self._simulation(), run.run_id)
        except SandboxError as exc:
            # The candidate converter could not run inside the simulation boundary: nothing judged, step Incomplete.
            obs.event("security.denied", action="sandbox.batch", run_id=run.run_id, reason=Reason.SANDBOX_UNAVAILABLE.value, detail=str(exc)[:120])
            empty = {"suite_size": 0, "executed": 0, "passed": 0, "failed": 0, "undetermined": 0, "by_scope": {}, "qualification": Qualification.INCOMPLETE.value, "failure_groups": []}
            verdict_art = self._artifact(run.run_id, "oracle_verdicts", [])
            self._commit(run.run_id, "a2_mandatory", qualification=Qualification.INCOMPLETE, summary={**empty, "reason": Reason.SANDBOX_UNAVAILABLE.value}, artifact=verdict_art)
            return None
        suite_art = self._artifact(run.run_id, "suite", result["cases"])
        verdict_art = self._artifact(run.run_id, "oracle_verdicts", result["verdicts"])
        obs.oracle_verdicts.add(result["executed"], {"bank": self.bank_id})
        obs.event("oracle.verdict", run_id=run.run_id, bank=self.bank_id, passed=result["passed"], failed=result["failed"], undetermined=result["undetermined"])
        summary = {k: result[k] for k in ("suite_size", "executed", "passed", "failed", "undetermined", "by_scope", "qualification", "failure_groups")}
        summary["suite_artifact"] = {"path": suite_art[0], "sha256": suite_art[1]}
        summary["baseline_review_id"] = run.baseline_review_id
        self._commit(run.run_id, "a2_mandatory", qualification=Qualification(result["qualification"]), summary=summary, artifact=verdict_art)
        return None

    async def _step_a2_adaptive(self, run: Run, usage: dict[str, Any]) -> RunStatus | None:
        committed = self._committed(run.run_id)
        mandatory_summary = committed["a2_mandatory"].summary or {}
        mandatory = {**mandatory_summary, "verdicts": self._load(committed["a2_mandatory"])}
        catalog = self._load(committed["a1_understanding"])
        risks = [c["text"] for c in catalog["claims"] if c["status"] == "Verified" and c["kind"] in ("edge_case", "risk") and not c.get("untrusted_content")]
        with self.db.session() as s:
            review = s.get(CatalogReviewRow, run.baseline_review_id)
            assert review is not None
        reviewed = json.loads(self.store.get("runs", review.artifact_path))
        if reviewed["corrections"]:
            risks.append(reviewed["corrections"])
        budget, trace = self._budget(run, "a2-conversion-testing"), self._trace(run, "a2-conversion-testing")
        if self._hosted(run):
            inputs = {"build": run.gateway_build or "", "mode": run.ai_mode, "mandatory": mandatory, "risks": risks, "kit_digest": run.kit_digest}
            hosted = await self._invoke_hosted("a2-conversion-testing", run, budget, trace, inputs)
            plans = {"stop_reason": f"stopped:{Reason.HOSTED_AGENT_FAILED.value}", "mode": run.ai_mode} if hosted is None else {**hosted.output, "budget": hosted.budget}
            # Every hosted plan is re-executed and judged by this bank's oracle under the worker's identity.
            result = replay_a2(self.settings.kit_dir, bank_profile(self.bank_id), run.gateway_build or "", oracle_client(self.bank_id), mandatory, plans, trace, self._simulation())
            result["budget"] = budget.snapshot()
        else:
            result = await run_a2(
                self.settings.kit_dir,
                bank_profile(self.bank_id),
                run.gateway_build or "",
                oracle_client(self.bank_id),
                mandatory,
                risks,
                self._client(run, "a2-conversion-testing"),
                run.ai_mode,
                budget,
                trace,
                self._simulation(),
            )
        result["trace"] = trace.events
        art = self._artifact(run.run_id, "agent_trace_a2", result)
        summary = {k: result[k] for k in ("mode", "stop_reason", "plans_used", "probes_executed", "probes_failed", "duplicate_probe_rate", "escalations", "budget")}
        summary["derived_defects"] = result["derived_defects"]
        summary["claimed_defects"] = [{k: d.get(k) for k in ("rule_id", "field", "condition", "status")} for d in result["claimed_defects"]]
        summary["untested"] = result["untested"][:10]
        summary["baseline_review_id"] = run.baseline_review_id
        summary.update(self._policy_fields(trace))
        self._commit(run.run_id, "a2_adaptive", qualification=Qualification.UNKNOWN, summary=summary, artifact=art)
        return None

    async def _step_a3_drill(self, run: Run, usage: dict[str, Any]) -> RunStatus | None:
        permit = self._permit(run.permit_id)
        if permit is None:
            transition(self.db, run.run_id, RunStatus.WAITING_FOR_HUMAN, reason="PermitRequired", detail="Issue a SimPermit and resume the run.")
            return RunStatus.WAITING_FOR_HUMAN
        if permit.approved_by == run.requested_by and self.settings.factory_demo_single_user:
            with self.db.session() as s:
                s.add(BankAudit(actor="system", actor_type="system", action="permit.use", target=run.run_id, outcome="waived", reason=Reason.SOD_WAIVED_DEMO.value))
            obs.event("security.sod_waived", action="permit.use", run_id=run.run_id)
        elif permit.approved_by == run.requested_by:
            with self.db.session() as s:
                s.add(BankAudit(actor="system", actor_type="system", action="permit.use", target=run.run_id, outcome="rejected", reason=Reason.PERMIT_SELF_ISSUED.value))
            obs.event("security.denied", action="permit.use", run_id=run.run_id, reason=Reason.PERMIT_SELF_ISSUED.value)
            transition(self.db, run.run_id, RunStatus.WAITING_FOR_HUMAN, reason=Reason.PERMIT_SELF_ISSUED.value, detail="A different resilience lead must issue the SimPermit.")
            return RunStatus.WAITING_FOR_HUMAN
        with self.db.session() as s:
            env = s.get(DrillEnv, permit.env_id) or DrillEnv(env_id=permit.env_id, dirty=False)
            s.merge(env)
            env_state = {"dirty": env.dirty}
        budget, trace = self._budget(run, "a3-resilience-drill"), self._trace(run, "a3-resilience-drill")
        cleanup_fails = (self.settings.fault_inject or "") == "cleanup_fail"
        result = await run_a3(
            bank_profile(self.bank_id),
            permit,
            env_state,
            self._client(run, "a3-resilience-drill"),
            budget,
            trace,
            cleanup_fails=cleanup_fails,
            revalidate=lambda: self._drill_stop_reason(run.run_id, permit.permit_id),
            boundary=self._simulation(),
        )
        result["trace"] = trace.events
        with self.db.session() as s:
            env = s.get(DrillEnv, permit.env_id)
            assert env is not None
            env.dirty = result["env_dirty"]
            env.last_run_id = run.run_id
            env.last_cleanup_at = utcnow()
            env.last_cleanup_ok = not result["env_dirty"]
        art = self._artifact(run.run_id, "drill_results", result)
        q = Qualification.PASSED if result["mandatory_passed"] else Qualification.FAILED if result["mandatory_passed"] is False else Qualification.INCOMPLETE
        summary = {
            "mandatory_passed": result["mandatory_passed"],
            "denials": result["denials"],
            "env_dirty": result["env_dirty"],
            "worst_recovery_seconds": result["worst_recovery_seconds"],
            "drills": [{k: d[k] for k in ("scenario", "intensity", "passed", "reasons", "recovery_seconds", "mandatory")} for d in result["drills"]],
            "optional_findings": {status: sum(f["status"] == status for f in result["optional_findings"]) for status in ("Verified", "Contradicted", "Unverified")},
            "budget": result["budget"],
            **self._policy_fields(trace),
        }
        self._commit(run.run_id, "a3_drill", qualification=q, summary=summary, artifact=art)
        return None

    @staticmethod
    def _policy_fields(trace: Trace) -> dict[str, Any]:
        """Policy version, digest, decision counts and escalations for the step summary; empty when the policy is off."""
        try:
            summary = policy_summary(trace.events, trace.bundle.policy() if trace.bundle is not None else active_policy())
        except PolicyError as exc:  # changed after preflight; agents already refuse to build, record rather than crash
            return {"policy": {"status": "invalid", "detail": str(exc)[:200]}}
        return {**({"policy": summary} if summary is not None else {}), **({"harness": trace.bundle.ref()} if trace.bundle is not None else {})}

    def _drill_stop_reason(self, run_id: str, permit_id: str) -> tuple[Reason, str] | None:
        """Re-read before each fault injection: a revoked/expired permit or a cancelled run stops further drills."""
        with self.db.session() as s:
            row = s.get(SimPermitRow, permit_id)
            run = s.get(Run, run_id)
            if row is None or row.revoked:
                return Reason.PERMIT_REVOKED, "permit revoked after the run started"
            if as_utc(row.expires_at) <= utcnow():
                return Reason.PERMIT_EXPIRED, "permit expired during the run"
            if run is None or RunStatus(run.status) != RunStatus.RUNNING or run.lease_owner != self.owner:
                return Reason.RUN_NOT_ACTIVE, "run cancelled or no longer owned by this worker"
        return None

    def _permit(self, permit_id: str | None) -> SimPermit | None:
        if not permit_id:
            return None
        with self.db.session() as s:
            row = s.get(SimPermitRow, permit_id)
            if row is None or row.revoked:
                return None
            return SimPermit(
                permit_id=row.permit_id,
                bank_id=self.bank_id,
                env_id=row.env_id,
                fault_types=row.fault_types,
                max_intensity=row.max_intensity,
                max_duration_s=row.max_duration_s,
                expires_at=row.expires_at,
                approved_by=row.approved_by,
            )

    async def _step_a5_evidence(self, run: Run, usage: dict[str, Any]) -> RunStatus | None:
        package_id = f"pkg-{digest([run.run_id, 'readiness', 1])[:12]}"
        path = f"packages/{package_id}.json"
        if self.store.exists("evidence", path):
            env = load_envelope(self.store, path)
            report = verify_package(env, evidence_trust(self.bank_id), self.store)
            manifest = EvidenceManifest.model_validate(env.payload)
            known_incomplete = (
                manifest.status == "Incomplete"
                and report.signature_ok
                and set(report.reasons) <= {"ArtifactUnavailable", "PackageIncomplete", Reason.MISSING_ARTIFACT.value}
                and all(c["ok"] or c.get("reason") == Reason.MISSING_ARTIFACT.value for c in report.artifact_checks)
            )
            if (not report.ok and not known_incomplete) or manifest.run_id != run.run_id or manifest.bank_id != self.bank_id or manifest.harness != self._bundle(run).ref():
                transition(self.db, run.run_id, RunStatus.FAILED, reason=Reason.DIGEST_MISMATCH.value, qualification=Qualification.INCOMPLETE)
                obs.event("evidence.resume_denied", run_id=run.run_id, reason=Reason.DIGEST_MISMATCH.value)
                return RunStatus.FAILED
            self._commit_evidence(run, manifest, path, digest(env), env.kid)
            return None
        committed = self._committed(run.run_id)
        artifacts: dict[str, tuple[str, str]] = {}
        names = {"preflight": "kit_verification", "a1_understanding": "catalog", "a2_mandatory": "oracle_verdicts", "a2_adaptive": "agent_trace_a2", "a3_drill": "drill_results"}
        for step, aid in names.items():
            st = committed.get(step)
            if st and st.artifact_path and st.artifact_sha256:
                artifacts[aid] = (st.artifact_path, st.artifact_sha256)
        with self.db.session() as s:
            review = s.get(CatalogReviewRow, run.baseline_review_id) if run.baseline_review_id else None
            if review is not None and review.decision == "Approved":
                artifacts["catalog_review"] = (review.artifact_path, review.artifact_sha256)
        if "a2_mandatory" in committed and committed["a2_mandatory"].summary:
            sa = committed["a2_mandatory"].summary.get("suite_artifact")
            if sa:
                artifacts["suite"] = (sa["path"], sa["sha256"])
        facts = {
            "rule_version": "1.0.0",
            "kit": {**(committed["preflight"].summary or {}), "ok": True} if "preflight" in committed else None,
            "mandatory": {k: (committed["a2_mandatory"].summary or {}).get(k) for k in ("suite_size", "passed", "failed", "undetermined")} if "a2_mandatory" in committed else None,
            "drill": {k: (committed["a3_drill"].summary or {}).get(k) for k in ("mandatory_passed", "worst_recovery_seconds")} if "a3_drill" in committed else None,
            "a2": {k: (committed["a2_adaptive"].summary or {}).get(k) for k in ("probes_executed", "plans_used", "derived_defects")} if "a2_adaptive" in committed else None,
        }
        llm_claims, open_items, status = [], [], "baseline"
        budget, trace = self._budget(run, "a5-evidence"), self._trace(run, "a5-evidence")
        from factory.contracts import EvidenceArtifact

        arts = {a: EvidenceArtifact(artifact_id=a, kind=a, path=p, sha256=h) for a, (p, h) in artifacts.items()}
        if self._hosted(run):
            hosted = await self._invoke_hosted("a5-evidence", run, budget, trace, {"facts": facts, "artifact_ids": sorted(arts)})
            if hosted is None:
                status = f"llm_unavailable:{Reason.HOSTED_AGENT_FAILED.value}"
            else:
                status = str(hosted.output["status"])[:80]
                llm_claims, open_items = check_narrative(hosted.output["draft"], facts, arts) if status == "drafted" else ([], [])
        elif (client := self._client(run, "a5-evidence")) is not None:
            llm_claims, open_items, status = await draft_claims_llm(client, facts, arts, budget, trace)
        run_dict = {"run_id": run.run_id, "bank_scope": run.bank_scope, "kit_version": run.kit_version, "gateway_build": run.gateway_build, "model": run.model, "prompt_version": run.prompt_version}
        run_dict["harness"] = self._bundle(run).ref()
        manifest = build_manifest(run=run_dict, artifacts=artifacts, facts=facts, llm_claims=llm_claims, open_items=open_items)
        manifest.package_id = package_id
        manifest.draft_status = status
        manifest.draft_budget = budget.snapshot()
        path, sha, env = seal(manifest, evidence_signer(self.bank_id), self.store)
        self._commit_evidence(run, manifest, path, sha, env.kid, trace)
        return None

    def _commit_evidence(self, run: Run, manifest: EvidenceManifest, path: str, sha: str, kid: str, trace: Trace | None = None) -> None:
        self._commit(
            run.run_id,
            "a5_evidence",
            qualification=Qualification.UNKNOWN,
            summary={
                "package_id": manifest.package_id,
                "status": manifest.status,
                "claims": len(manifest.claims),
                "unverified_claims": sum(c.status != "Verified" for c in manifest.claims),
                "contradicted_claims": sum(c.status == "Contradicted" for c in manifest.claims),
                "narrative": manifest.draft_status or "stopped:MissingDraftProvenance",
                "open_items": manifest.open_items[:10],
                "budget": manifest.draft_budget or {},
                **(self._policy_fields(trace) if trace is not None else {"harness": self._bundle(run).ref()}),
            },
            artifact=None,
            package=EvidencePackageRow(package_id=manifest.package_id, run_id=run.run_id, kind="readiness", version=1, status=manifest.status, manifest_path=path, manifest_sha256=sha, kid=kid),
        )

    async def _step_finalize(self, run: Run, usage: dict[str, Any]) -> RunStatus | None:
        committed = self._committed(run.run_id)
        quals = [Qualification(committed[s].qualification) for s in ("a2_mandatory", "a3_drill") if s in committed]
        if len(quals) < 2:
            final = Qualification.INCOMPLETE
        elif Qualification.FAILED in quals:
            final = Qualification.FAILED
        elif all(q == Qualification.PASSED for q in quals):
            final = Qualification.PASSED
        else:
            final = Qualification.INCOMPLETE
        if final == Qualification.PASSED:
            evidence_step = committed.get("a5_evidence")
            evidence_summary = evidence_step.summary if evidence_step is not None else None
            with self.db.session() as s:
                package = s.get(EvidencePackageRow, evidence_summary["package_id"]) if evidence_summary is not None else None
            if package is None or package.status != "Sealed" or not verify_package(load_envelope(self.store, package.manifest_path), evidence_trust(self.bank_id), self.store).ok:
                final = Qualification.INCOMPLETE
        if final == Qualification.PASSED and run.ai_mode != "baseline":
            for name in ("a1_understanding", "a2_adaptive", "a3_drill", "a5_evidence"):
                summary = committed[name].summary or {}
                stop = str(summary.get("stop_reason") or summary.get("narrative") or "")
                if ((summary.get("budget") or {}).get("exhausted")) or stop.startswith(("stopped:", "llm_unavailable:")):
                    final = Qualification.INCOMPLETE
                    break
        usage_total = self._usage_totals(run.run_id)
        self._commit(
            run.run_id,
            "finalize",
            qualification=final,
            summary={"qualification": final.value, "usage": usage_total},
            artifact=None,
            run_updates={"usage": {**(self._run(run.run_id).usage or {}), **usage_total}},
        )
        transition(self.db, run.run_id, RunStatus.COMPLETED, qualification=final)
        return RunStatus.COMPLETED


def check_configuration(bank_id: str, model: str | None, *, bundle: HarnessBundle | None = None) -> list[str]:
    """US-01: deployment profile must be present, unexpired and in-country for every processing location.

    One exception: model inference may leave the country, inside the APAC data zone, when all data is synthetic.
    """
    s = get_settings()
    pinned = bundle is not None
    problems = []
    try:
        bundle = bundle or load_bundle(bank_id, model=model)
    except (HarnessConfigError, PolicyError) as exc:
        problems.append(f"harness configuration invalid: {exc}")
    dp = deployment_profile()
    if dp is None:
        return ["deployment profile missing"]
    if as_utc(dp.valid_until) <= utcnow():
        problems.append("deployment profile expired")
    if dp.country != s.factory_country:
        problems.append("deployment country mismatch")
    for loc_name in ("storage_location", "inference_location", "evaluation_location", "log_location", "recovery_location"):
        if getattr(dp, loc_name) != s.factory_region:
            problems.append(f"{loc_name} outside approved region")
    data_zone = dp.model_processing_scope == "apac-datazone"
    if data_zone and dp.data_classification != "synthetic-only":
        problems.append("data zone inference requires synthetic-only data")
    if set(dp.model_deployment_types) - ({"Standard", "DataZoneStandard"} if data_zone else {"Standard"}):
        problems.append("non-regional model deployment type permitted")
    profile = bank_profile(bank_id)
    if not fnmatch.fnmatch(dp.profile_id, profile.deployment_profile_id) and dp.profile_id != "LOCAL-DEV":
        problems.append("bank profile not bound to this deployment profile")
    if model and s.aoai_endpoint and model not in s.model_deployments:
        problems.append("model deployment not approved for this deployment")
    if model and bundle is not None:
        if any(a.model not in s.model_deployments for a in bundle.agents):
            problems.append("harness model deployment not approved for this deployment")
        try:
            runtime_binary()
        except HarnessConfigError as exc:
            problems.append(str(exc))
    if not pinned and (problem := policy_problem()):
        problems.append(problem)
    if s.drill_host == "aca-sandbox" and not (s.sandbox_group_id and s.sandbox_disk_image):
        problems.append("drill host aca-sandbox requires SANDBOX_GROUP_ID and a pinned SANDBOX_DISK_IMAGE")
    if s.is_azure and s.agent_host == "foundry-hosted" and not s.foundry_project_endpoint:
        problems.append("agent host foundry-hosted requires FOUNDRY_PROJECT_ENDPOINT")
    return problems
