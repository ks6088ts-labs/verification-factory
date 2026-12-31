"""Bank portal: verification workspace, drills, evidence review, receipts, mock-wave controls. One bank per app.

The bank scope is fixed by deployment (BANK_ID) and the caller's app roles; it is never taken from request bodies.
No page or API can trigger production cutover or rollback.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import timedelta
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import false, func, select

from factory import obs
from factory.agents.a3_drill import validate_permit_request
from factory.auth import DEV_USERS, Principal, principal_from_request, require, require_human
from factory.bank_services import WaveProducer, create_closure, issue_receipt, resubmit_evidence, review_catalog, review_package
from factory.canonical import new_id, utcnow
from factory.config import get_settings
from factory.contracts import CatalogReviewRequest, EvidenceVersionRequest, Reason, RunRequest, RunStatus
from factory.db import BankAudit, CatalogReviewRow, DrillEnv, EvidencePackageRow, ExportLog, ReceiptIssued, ReviewRow, Run, SimPermitRow, Step, WaveLocalState
from factory.evidence import load_envelope, verify_package
from factory.governance import CharterViolation, charter_table, model_lifecycle
from factory.harness.config import HarnessConfigError, load_bundle
from factory.orchestrator import RUN_STEPS, IdempotencyConflict, Orchestrator, PermitSelfIssued, cancel_run, check_configuration, create_run
from factory.policy import PolicyError, runtime_policy_ref
from factory.runtime import artifact_store, bank_db, bank_profile, deployment_profile, evidence_trust
from factory.twin.resilience import FAULT_TYPES
from factory.web.common import add_common, add_static, render, safe_return_path
from factory.web.guidance import NextStep, package_next_step, run_next_step, run_progress, usable_permits


def dispatch(bank_id: str, run_id: str) -> str:
    """Local: background thread. Azure: durable queue message (+ ARM job start as a fallback trigger)."""
    s = get_settings()
    if s.is_azure and s.storage_account_name:
        from azure.storage.queue import QueueClient

        from factory.runtime import credential

        q = QueueClient(f"https://{s.storage_account_name}.queue.core.windows.net", s.storage_queue_name, credential=credential())
        q.send_message(json.dumps({"run_id": run_id, "bank_id": bank_id}))
        if s.worker_job_resource_id:
            try:
                import httpx

                token = credential().get_token("https://management.azure.com/.default").token
                httpx.post(f"https://management.azure.com{s.worker_job_resource_id}/start?api-version=2024-03-01", headers={"Authorization": f"Bearer {token}"}, json={}, timeout=20)
            except Exception as exc:  # the queue trigger remains the source of truth
                obs.event("run.dispatch_fallback_failed", run_id=run_id, error=type(exc).__name__)
        return "queued"
    threading.Thread(target=lambda: Orchestrator(bank_id).process(run_id), daemon=True).start()
    return "local-thread"


def create_bank_app(bank_id: str) -> FastAPI:
    app = FastAPI(title=f"Migration factory — {bank_id}", docs_url=None, redoc_url=None)
    add_common(app, f"bank-portal:{bank_id}")
    add_static(app)
    db = bank_db(bank_id)
    store = artifact_store(bank_id)
    profile = bank_profile(bank_id)
    producer = WaveProducer(bank_id)
    op_role, aud_role, reader_role = f"Bank.{bank_id}.Operator", f"Bank.{bank_id}.Auditor", f"Bank.{bank_id}.Reader"
    lead_role = f"Bank.{bank_id}.ResilienceLead"
    expert_role = f"Bank.{bank_id}.LegacyExpert"
    any_bank_role = {op_role, aud_role, reader_role, lead_role, expert_role}
    app.state.producer = producer
    app.state.nav = "bank"
    app.state.bank_id = bank_id
    app.state.portal_name = profile.display_name

    def bank_user(request: Request) -> Principal:
        return require(request, any_roles=any_bank_role)

    def audit(p: Principal, action: str, target: str, outcome: str, reason: str | None = None) -> None:
        with db.session() as s:
            s.add(BankAudit(actor=p.oid, actor_type=p.kind, action=action, target=target, outcome=outcome, reason=reason))

    def next_steps(p: Principal, runs: list[Run]) -> dict[str, NextStep]:
        """What each run needs next, from the same state the services check. Evidence integrity is checked on its page."""
        ids = [r.run_id for r in runs]
        demo = get_settings().factory_demo_single_user
        with db.session() as s:
            permits = list(s.scalars(select(SimPermitRow).where(SimPermitRow.revoked == false())))
            pkgs = {k.run_id: k for k in s.scalars(select(EvidencePackageRow).where(EvidencePackageRow.run_id.in_(ids), EvidencePackageRow.kind == "readiness").order_by(EvidencePackageRow.version))}
            pkg_ids = [k.package_id for k in pkgs.values()]
            receipts = list(s.scalars(select(ReceiptIssued).where(ReceiptIssued.package_id.in_(pkg_ids))))
            reviewed = {row[0]: row[1] for row in s.execute(select(ReviewRow.package_id, func.max(ReviewRow.created_at)).where(ReviewRow.package_id.in_(pkg_ids)).group_by(ReviewRow.package_id))}
            done: dict[str, set[str]] = {}
            for run_id, step in s.execute(select(Step.run_id, Step.step).where(Step.run_id.in_(ids))):
                done.setdefault(run_id, set()).add(step)
            result = {}
            for r in runs:
                pkg = pkgs.get(r.run_id)
                package = None
                if pkg is not None:
                    mine = [x for x in receipts if x.package_id == pkg.package_id]
                    package = package_next_step(bank_id, pkg, r, p, receipts=mine, reviewed_at=reviewed.get(pkg.package_id), demo=demo)
                current = next((x for x in RUN_STEPS.get(r.run_type, []) if x not in done.get(r.run_id, set())), None)
                result[r.run_id] = run_next_step(bank_id, r, p, permits=run_permits(p, r, permits), current_step=current, package=package, demo=demo)
            return result

    def run_permits(p: Principal, run: Run, permits: list[SimPermitRow]) -> list[SimPermitRow]:
        users = [run.requested_by, *([p.oid] if p.has_role(op_role) else [])]
        return usable_permits(permits, utcnow(), not_issued_by=users, demo=get_settings().factory_demo_single_user)

    # ------------------------------------------------------------ pages

    @app.get("/", response_class=HTMLResponse)
    def workspace(request: Request) -> HTMLResponse:
        p = bank_user(request)
        with db.session() as s:
            runs = list(s.scalars(select(Run).order_by(Run.created_at.desc()).limit(25)))
            permits = list(s.scalars(select(SimPermitRow).where(SimPermitRow.revoked == false()).order_by(SimPermitRow.created_at.desc()).limit(10)))
            for r in runs + permits:
                s.expunge(r)
        problems = check_configuration(bank_id, None)
        permits = usable_permits(permits, utcnow(), not_issued_by=[p.oid], demo=get_settings().factory_demo_single_user)
        return render(
            request,
            "bank_workspace.html",
            f"{profile.display_name} workspace",
            bank=profile,
            runs=runs,
            next_steps=next_steps(p, runs),
            permits=permits,
            problems=problems,
            dp=deployment_profile(),
            can_operate=p.has_role(op_role),
            idem=str(uuid.uuid4()),
            models=get_settings().model_deployments if get_settings().aoai_endpoint else [],
            ai_available=bool(get_settings().aoai_endpoint),
        )

    @app.post("/runs")
    def start_run(
        request: Request,
        idempotency_key: str = Form(...),
        gateway_build: str = Form(...),
        ai_mode: str = Form("hybrid"),
        permit_id: str = Form(""),
        model: str = Form(""),
        run_type: str = Form("bank-regression"),
    ) -> Any:
        p = require(request, role=op_role)
        try:
            req = RunRequest(gateway_build=gateway_build, ai_mode=ai_mode, permit_id=permit_id or None, model=model or None, idempotency_key=idempotency_key, run_type=run_type)  # type: ignore[arg-type]
            run, created = create_run(db, bank_id, req, p.oid, p.name)
        except IdempotencyConflict as exc:
            raise HTTPException(409, "idempotency key reused with different content") from exc
        except PermitSelfIssued as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if created:
            dispatch(bank_id, run.run_id)
        return RedirectResponse(f"{request.scope.get('root_path', '')}/runs/{run.run_id}", status_code=303)

    @app.get("/runs/{run_id}", response_class=HTMLResponse)
    def run_page(request: Request, run_id: str) -> HTMLResponse:
        p = bank_user(request)
        with db.session() as s:
            run = s.get(Run, run_id)
            if run is None:
                raise HTTPException(404, "run not found")
            steps = {st.step: st for st in s.scalars(select(Step).where(Step.run_id == run_id))}
            pkg = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == run_id))
            permits = list(s.scalars(select(SimPermitRow).where(SimPermitRow.revoked == false())))
            catalog_reviews = list(s.scalars(select(CatalogReviewRow).where(CatalogReviewRow.run_id == run_id).order_by(CatalogReviewRow.version)))
            for o in [run, pkg, *steps.values(), *permits, *catalog_reviews]:
                if o is not None:
                    s.expunge(o)
        catalog = None
        if "a1_understanding" in steps and steps["a1_understanding"].artifact_path:
            catalog = json.loads(store.get("runs", steps["a1_understanding"].artifact_path or ""))
        return render(
            request,
            "bank_run.html",
            f"Run {run_id}",
            bank=profile,
            run=run,
            steps=steps,
            pkg=pkg,
            catalog=catalog,
            permits=run_permits(p, run, permits),
            next=next_steps(p, [run])[run_id],
            progress=run_progress(run, steps, RUN_STEPS.get(run.run_type, RUN_STEPS["bank-regression"])),
            can_operate=p.has_role(op_role),
            can_review_catalog=p.has_role(expert_role) and not p.is_agent,
            catalog_reviews=catalog_reviews,
        )

    @app.post("/runs/{run_id}/catalog-review")
    def catalog_review(
        request: Request,
        run_id: str,
        state_version: int = Form(...),
        catalog_sha256: str = Form(...),
        decision: str = Form(...),
        reasons: str = Form(...),
        corrections: str = Form(""),
    ) -> Any:
        p = require_human(request, role=expert_role)
        try:
            body = CatalogReviewRequest(state_version=state_version, catalog_sha256=catalog_sha256, decision=decision, reasons=reasons, corrections=corrections)  # type: ignore[arg-type]
            review_catalog(bank_id, run_id, p, body)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return RedirectResponse(f"{request.scope.get('root_path', '')}/runs/{run_id}", status_code=303)

    @app.post("/api/runs/{run_id}/catalog-review", status_code=201)
    def api_catalog_review(request: Request, run_id: str, body: CatalogReviewRequest) -> Any:
        p = require_human(request, role=expert_role)
        try:
            row = review_catalog(bank_id, run_id, p, body)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"review_id": row.review_id, "version": row.version, "decision": row.decision}

    @app.get("/runs/{run_id}/trace", response_class=HTMLResponse)
    def trace_page(request: Request, run_id: str) -> HTMLResponse:
        bank_user(request)
        with db.session() as s:
            st = s.get(Step, (run_id, "a2_adaptive"))
            path = st.artifact_path if st else None
        if not path:
            raise HTTPException(404, "no adaptive testing trace yet")
        data = json.loads(store.get("runs", path))
        return render(request, "bank_trace.html", f"Agent trace {run_id}", run_id=run_id, data=data)

    @app.get("/runs/{run_id}/failures", response_class=HTMLResponse)
    def failures_page(request: Request, run_id: str) -> HTMLResponse:
        bank_user(request)
        with db.session() as s:
            st = s.get(Step, (run_id, "a2_mandatory"))
            path = st.artifact_path if st else None
        if not path:
            raise HTTPException(404, "no verdicts yet")
        verdicts = [v for v in json.loads(store.get("runs", path)) if v["qualification"] != "Passed"]
        return render(request, "bank_failures.html", f"Failed cases {run_id}", run_id=run_id, verdicts=verdicts)

    @app.post("/runs/{run_id}/cancel")
    def cancel(request: Request, run_id: str) -> Any:
        p = require(request, role=op_role)
        cancel_run(db, run_id, p.oid)
        return RedirectResponse(f"{request.scope.get('root_path', '')}/runs/{run_id}", status_code=303)

    @app.post("/runs/{run_id}/resume")
    def resume(request: Request, run_id: str, permit_id: str = Form(...)) -> Any:
        p = require(request, role=op_role)
        with db.session() as s:
            run = s.get(Run, run_id)
            if run is None or run.status != RunStatus.WAITING_FOR_HUMAN.value:
                raise HTTPException(409, "run is not waiting for input")
            requester = run.requested_by
        with db.session() as s:
            permit = s.get(SimPermitRow, permit_id)
            if permit is None or permit.revoked:
                raise HTTPException(409, "PermitInvalid")
            if permit.approved_by in (requester, p.oid) and get_settings().factory_demo_single_user:
                audit(p, "permit.use", run_id, "waived", Reason.SOD_WAIVED_DEMO.value)
            elif permit.approved_by in (requester, p.oid):
                audit(p, "run.resume", run_id, "rejected", "PermitSelfIssued")
                raise HTTPException(403, "PermitSelfIssued: a different resilience lead must issue the SimPermit")
            run = s.get(Run, run_id)
            assert run is not None
            run.permit_id = permit_id
        audit(p, "run.resume", run_id, "ok")
        dispatch(bank_id, run_id)
        return RedirectResponse(f"{request.scope.get('root_path', '')}/runs/{run_id}", status_code=303)

    @app.get("/drills", response_class=HTMLResponse)
    def drills(request: Request) -> HTMLResponse:
        p = bank_user(request)
        with db.session() as s:
            permits = list(s.scalars(select(SimPermitRow).order_by(SimPermitRow.created_at.desc())))
            envs = list(s.scalars(select(DrillEnv)))
            for o in permits + envs:
                s.expunge(o)
        return render(
            request,
            "bank_drills.html",
            "Drills and SimPermits",
            bank=profile,
            permits=permits,
            envs=envs,
            faults=FAULT_TYPES,
            can_issue=p.has_role(lead_role) and not p.is_agent,
            now=utcnow(),
        )

    @app.post("/permits")
    def create_permit(
        request: Request, env_id: str = Form(...), fault_types: list[str] = Form(...), max_intensity: float = Form(1.5), max_duration_s: int = Form(600), valid_hours: int = Form(8)
    ) -> Any:
        p = require_human(request, role=lead_role)
        problems = validate_permit_request(profile, env_id, list(fault_types), max_intensity, max_duration_s, valid_hours)
        if problems:
            audit(p, "permit.create", env_id[:120], "rejected", ",".join(problems))
            obs.event("security.denied", action="permit.create", reason=",".join(problems), actor_type=p.kind)
            obs.denials.add(1, {"action": "permit"})
            raise HTTPException(400, f"permit refused: {', '.join(problems)}")
        permit_id = new_id("permit")
        with db.session() as s:
            s.add(
                SimPermitRow(
                    permit_id=permit_id,
                    env_id=env_id,
                    fault_types=list(fault_types),
                    max_intensity=max_intensity,
                    max_duration_s=max_duration_s,
                    expires_at=utcnow() + timedelta(hours=valid_hours),
                    approved_by=p.oid,
                    approved_by_name=p.name,
                )
            )
        audit(p, "permit.create", permit_id, "ok")
        return RedirectResponse(f"{request.scope.get('root_path', '')}/drills", status_code=303)

    @app.post("/permits/{permit_id}/revoke")
    def revoke_permit(request: Request, permit_id: str) -> Any:
        p = require_human(request, role=lead_role)
        with db.session() as s:
            row = s.get(SimPermitRow, permit_id)
            if row:
                row.revoked = True
        audit(p, "permit.revoke", permit_id, "ok" if row else "rejected")
        return RedirectResponse(f"{request.scope.get('root_path', '')}/drills", status_code=303)

    @app.post("/drill-envs/{env_id}/confirm-cleanup")
    def confirm_cleanup(request: Request, env_id: str) -> Any:
        p = require_human(request, role=lead_role)
        with db.session() as s:
            env = s.get(DrillEnv, env_id)
            if env:
                env.dirty = False
                env.last_cleanup_ok = True
                env.last_cleanup_at = utcnow()
        audit(p, "drill_env.cleanup_confirmed", env_id, "ok")
        return RedirectResponse(f"{request.scope.get('root_path', '')}/drills", status_code=303)

    @app.get("/evidence", response_class=HTMLResponse)
    def evidence_list(request: Request) -> HTMLResponse:
        bank_user(request)
        with db.session() as s:
            pkgs = list(s.scalars(select(EvidencePackageRow).order_by(EvidencePackageRow.created_at.desc()).limit(30)))
            receipts = list(s.scalars(select(ReceiptIssued).order_by(ReceiptIssued.issued_at.desc()).limit(20)))
            exports = list(s.scalars(select(ExportLog).order_by(ExportLog.at.desc()).limit(20)))
            for o in pkgs + receipts + exports:
                s.expunge(o)
        return render(request, "bank_evidence_list.html", "Evidence", pkgs=pkgs, receipts=receipts, exports=exports)

    @app.get("/evidence/{package_id}", response_class=HTMLResponse)
    def evidence_page(request: Request, package_id: str) -> HTMLResponse:
        p = bank_user(request)
        with db.session() as s:
            pkg = s.get(EvidencePackageRow, package_id)
            if pkg is None:
                raise HTTPException(404, "package not found")
            reviews = list(s.scalars(select(ReviewRow).where(ReviewRow.package_id == package_id)))
            run = s.get(Run, pkg.run_id)
            revocation_pending = s.scalar(select(ReceiptIssued.receipt_id).where(ReceiptIssued.send_status == "RevokePending").limit(1)) is not None
            receipts = list(s.scalars(select(ReceiptIssued).where(ReceiptIssued.package_id == package_id).order_by(ReceiptIssued.issued_at.desc())))
            for o in [pkg, run, *reviews, *receipts]:
                s.expunge(o)
        assert run is not None
        env = load_envelope(store, pkg.manifest_path)
        report = verify_package(env, evidence_trust(bank_id), store)
        return render(
            request,
            "bank_evidence.html",
            f"Evidence {package_id}",
            pkg=pkg,
            manifest=env.payload,
            kid=env.kid,
            report=report,
            reviews=reviews,
            receipts=receipts,
            run=run,
            next=package_next_step(
                bank_id,
                pkg,
                run,
                p,
                receipts=receipts,
                reviewed_at=max((r.created_at for r in reviews), default=None),
                integrity_ok=report.ok,
                demo=get_settings().factory_demo_single_user,
            ),
            can_review=p.has_role(aud_role) and not p.is_agent and (run.requested_by != p.oid or get_settings().factory_demo_single_user),
            can_operate=p.has_role(op_role),
            idem=str(uuid.uuid4()),
            revocation_pending=revocation_pending,
        )

    @app.post("/evidence/{package_id}/review")
    def review(request: Request, package_id: str, decision: str = Form(...), reasons: str = Form(...)) -> Any:
        p = require_human(request, role=aud_role)
        try:
            review_package(bank_id, package_id, p, decision, reasons)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return RedirectResponse(f"{request.scope.get('root_path', '')}/evidence/{package_id}", status_code=303)

    @app.post("/evidence/{package_id}/receipt")
    def share_receipt(request: Request, package_id: str) -> Any:
        p = require_human(request, role=op_role)
        try:
            result = issue_receipt(bank_id, package_id, p)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        audit(p, "receipt.issue", package_id, "ok" if result["sent"] else "denied")
        if not result["sent"]:
            raise HTTPException(409, {"reason_codes": result.get("reasons", result.get("reason_codes", [])), "send_status": result.get("send_status", "Denied")})
        return RedirectResponse(f"{request.scope.get('root_path', '')}/evidence", status_code=303)

    @app.post("/evidence/{package_id}/resubmit")
    def resubmit(request: Request, package_id: str, idempotency_key: str = Form(...), reasons: str = Form(...), run_id: str = Form("")) -> Any:
        p = require_human(request, role=op_role)
        try:
            row = resubmit_evidence(bank_id, package_id, p, EvidenceVersionRequest(idempotency_key=idempotency_key, reasons=reasons, run_id=run_id or None))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return RedirectResponse(f"{request.scope.get('root_path', '')}/evidence/{row.package_id}", status_code=303)

    @app.post("/evidence/{package_id}/closure")
    def closure(request: Request, package_id: str, idempotency_key: str = Form(...), reasons: str = Form(...)) -> Any:
        p = require_human(request, role=op_role)
        try:
            row = create_closure(bank_id, package_id, p, EvidenceVersionRequest(idempotency_key=idempotency_key, reasons=reasons))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return RedirectResponse(f"{request.scope.get('root_path', '')}/evidence/{row.package_id}", status_code=303)

    @app.get("/wave", response_class=HTMLResponse)
    def wave(request: Request) -> HTMLResponse:
        p = bank_user(request)
        with db.session() as s:
            st = s.get(WaveLocalState, "current")
            if st:
                s.expunge(st)
        try:
            from factory.bank_services import fed_client

            control = fed_client(bank_id).control()
        except Exception as exc:
            control = {"error": type(exc).__name__}
        return render(request, "bank_wave.html", "Mock wave", state=st, control=control, can_operate=p.has_role(op_role))

    @app.post("/wave/inject")
    def inject(request: Request, mode: str = Form("")) -> Any:
        p = require(request, role=op_role)
        if mode not in ("", "reject_spike", "integrity", "heartbeat_stop", "small_population"):
            raise HTTPException(400, "unknown injection")
        producer.set_injection(mode or None)
        audit(p, "wave.inject", mode or "clear", "ok")
        return RedirectResponse(f"{request.scope.get('root_path', '')}/wave", status_code=303)

    @app.get("/audit", response_class=HTMLResponse)
    def audit_page(request: Request) -> HTMLResponse:
        bank_user(request)
        with db.session() as s:
            rows = list(s.scalars(select(BankAudit).order_by(BankAudit.at.desc()).limit(100)))
            for r in rows:
                s.expunge(r)
        return render(request, "audit.html", "Audit log", rows=rows)

    # ------------------------------------------------------------ JSON API

    def run_json(r: Run) -> dict[str, Any]:
        return {
            k: getattr(r, k)
            for k in (
                "run_id",
                "bank_scope",
                "run_type",
                "status",
                "qualification",
                "reason",
                "gateway_build",
                "ai_mode",
                "model",
                "kit_version",
                "created_at",
                "updated_at",
                "usage",
                "harness_sha256",
                "state_version",
                "baseline_review_id",
            )
        }

    @app.get("/api/runs")
    def api_runs(request: Request) -> list[dict[str, Any]]:
        bank_user(request)
        with db.session() as s:
            return [run_json(r) for r in s.scalars(select(Run).order_by(Run.created_at.desc()).limit(50))]

    @app.post("/api/runs", status_code=202)
    def api_create(request: Request, body: RunRequest) -> Any:
        p = require(request, role=op_role)
        try:
            run, created = create_run(db, bank_id, body, p.oid, p.name)
        except IdempotencyConflict as exc:
            raise HTTPException(409, "IdempotencyConflict") from exc
        except PermitSelfIssued as exc:
            raise HTTPException(403, "PermitSelfIssued") from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if created:
            dispatch(bank_id, run.run_id)
        return JSONResponse(
            {
                "run_id": run.run_id,
                "bank_scope": bank_id,
                "status": run.status,
                "created": created,
                "idempotency_key": body.idempotency_key,
                "state_version": run.state_version,
                "harness_sha256": run.harness_sha256,
            },
            status_code=202 if created else 200,
        )

    @app.get("/api/runs/{run_id}")
    def api_run(request: Request, run_id: str) -> dict[str, Any]:
        bank_user(request)
        with db.session() as s:
            r = s.get(Run, run_id)
            if r is None:
                raise HTTPException(404, "not found")
            steps = {
                st.step: {"qualification": st.qualification, "summary": st.summary, "artifact_sha256": st.artifact_sha256, "committed_at": st.committed_at}
                for st in s.scalars(select(Step).where(Step.run_id == run_id))
            }
            return {**run_json(r), "steps": steps}

    @app.get("/api/governance")
    def api_governance(request: Request) -> dict[str, Any]:
        bank_user(request)
        try:
            bundle = load_bundle(bank_id)
            harness = {**bundle.ref(), "status": "valid", "agents": [{"name": a.name, "model": a.model, "tools": list(a.tools), "limits": a.limits.model_dump()} for a in bundle.agents]}
            prompt_version = bundle.prompt_version
        except (HarnessConfigError, PolicyError, CharterViolation) as exc:
            obs.event("harness.configuration_invalid", scope=bank_id, error=type(exc).__name__)
            harness, prompt_version = {"status": "invalid", "reason": type(exc).__name__}, None
        return {
            "bank_id": bank_id,
            "agents": charter_table(),
            "human_roles": {
                op_role: "start runs and share receipts",
                lead_role: "issue/revoke SimPermits and confirm drill cleanup (never the run requester)",
                aud_role: "accept or reject evidence packages (never the run requester)",
                expert_role: "confirm a fixed specification version before testing",
            },
            "production_actions": "none: no endpoint, tool or credential can switch, roll back or inject faults into a payment system",
            "prompt_version": prompt_version,
            "harness": harness,
            "runtime_policy": runtime_policy_ref(),
            "agent_host": get_settings().agent_host,
            "drill_host": get_settings().drill_host,
            "models": model_lifecycle(get_settings().model_deployments, utcnow().date()),
        }

    @app.api_route("/api/banks/{other_bank}/{rest:path}", methods=["GET", "POST"])
    def api_other_bank(request: Request, other_bank: str, rest: str) -> Any:
        """Any attempt to address another bank's scope through this portal is denied and audited (US-01 AC3)."""
        p = principal_from_request(request)
        if other_bank != bank_id:
            audit(p, "scope.access", f"{other_bank}/{rest}"[:120], "rejected", "ScopeDenied")
            obs.event("security.denied", action="scope.access", reason="ScopeDenied", actor_type=p.kind)
            obs.denials.add(1, {"action": "scope"})
            raise HTTPException(403, "ScopeDenied")
        raise HTTPException(404, "use the unscoped API on this portal")

    @app.get("/api/evidence/{package_id}")
    def api_evidence(request: Request, package_id: str) -> dict[str, Any]:
        bank_user(request)
        with db.session() as session:
            package = session.get(EvidencePackageRow, package_id)
            if package is None:
                raise HTTPException(404, "not found")
            envelope = load_envelope(store, package.manifest_path)
            review_status = package.review_status
        return {
            "bank_id": bank_id,
            "manifest": envelope.payload,
            "review_status": review_status,
            "verification": verify_package(envelope, evidence_trust(bank_id), store).to_dict(),
        }

    @app.post("/api/evidence/{package_id}/verify")
    def api_verify(request: Request, package_id: str) -> dict[str, Any]:
        bank_user(request)
        with db.session() as s:
            pkg = s.get(EvidencePackageRow, package_id)
            if pkg is None:
                raise HTTPException(404, "not found")
            path = pkg.manifest_path
        return verify_package(load_envelope(store, path), evidence_trust(bank_id), store).to_dict()

    if not get_settings().is_azure:

        @app.get("/dev/login", response_class=HTMLResponse)
        def dev_login(request: Request, user: str = "", next: str = "") -> Any:
            prefix = request.scope.get("root_path", "")
            if user in DEV_USERS:
                home = f"{prefix}/"
                if prefix and not any(r in any_bank_role for r in DEV_USERS[user]["roles"]):
                    home = "/fed/"  # no role in this bank, for example the second CAB member
                resp = RedirectResponse(safe_return_path(next) or home, status_code=303)
                resp.set_cookie("dev_user", user, path="/")
                return resp
            return render(request, "dev_login.html", "Choose a person", users=DEV_USERS)

    return app
