"""Federation portal: wave readiness, frozen snapshots, CAB decisions, monitoring history, ingest APIs.

Only allow-listed shared receipts and metric windows ever reach this service. Ingest callers are bank portal managed
identities with the app role Ingest.<bank>; the participant is derived from that role, not from the request body.
"""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select

from factory.auth import Principal, principal_from_request, require, require_human
from factory.canonical import as_utc, utcnow
from factory.config import get_settings
from factory.contracts import SharedMetricWindow, SignedEnvelope
from factory.db import AlertRow, FedAudit, Heartbeat, MonitorDecisionRow, MonitorState, NotificationRow, SnapshotRow
from factory.federation.service import DecisionRejected, Federation
from factory.monitor.engine import ingest_window, record_monitor_decision
from factory.runtime import fed_db, participants, receipt_trust
from factory.web.common import add_common, add_static, render
from factory.web.guidance import NextStep, wave_next_step

FED_ROLES = {"Federation.PMO", "Federation.CAB", "Federation.Reader"}


@lru_cache
def federation_service() -> Federation:
    trust, kid_map = receipt_trust()
    return Federation(fed_db(), get_settings().kit_dir, trust, kid_map, participants())


def _ingest_participant(p: Principal) -> str:
    for part in participants():
        if p.has_role(f"Ingest.{part['bank_scope']}"):
            return part["participant_id"]
    raise HTTPException(403, "Ingest role required")


def create_fed_app() -> FastAPI:
    app = FastAPI(title="Migration factory — federation", docs_url=None, redoc_url=None)
    add_common(app, "fed-portal")
    add_static(app)
    app.state.nav = "fed"
    fed = federation_service()
    db = fed_db()

    def fed_user(request: Request) -> Principal:
        return require(request, any_roles=FED_ROLES)

    def next_step(p: Principal, readiness: str, current: SnapshotRow | None) -> NextStep:
        with db.session() as s:
            open_alerts = int(s.scalar(select(func.count()).select_from(AlertRow).where(AlertRow.status == "Open")) or 0)
        approvers = fed.approvers(current.snapshot_id) if current is not None else []
        return wave_next_step(readiness, fed.wave(), current, p, approvers=approvers, open_alerts=open_alerts, demo=get_settings().factory_demo_single_user)

    @app.get("/", response_class=HTMLResponse)
    def board(request: Request) -> HTMLResponse:
        p = fed_user(request)
        readiness, statuses = fed.wave_status()
        wave = fed.wave()
        snaps = fed.snapshots()
        current = next((sn for sn in snaps if sn.snapshot_id == wave.current_snapshot_id), None)
        return render(
            request,
            "fed_board.html",
            "Wave readiness",
            wave=wave,
            readiness=readiness,
            statuses=statuses,
            snapshots=snaps,
            current=current,
            decisions=fed.decisions(),
            next=next_step(p, readiness.value, current),
            can_snapshot=p.has_role("Federation.PMO"),
            can_decide=p.has_role("Federation.CAB") and not p.is_agent,
        )

    @app.post("/waves/{wave_id}/snapshots")
    def snapshot(request: Request, wave_id: str, state_version: int = Form(...)) -> Any:
        p = require_human(request, role="Federation.PMO")
        try:
            snap = fed.create_snapshot(p, wave_id, expected_state_version=state_version)
        except DecisionRejected as exc:
            raise HTTPException(409 if exc.reason.value == "StaleVersion" else 403, f"{exc.reason.value}: {exc.detail}") from exc
        return RedirectResponse(f"{request.scope.get('root_path', '')}/snapshots/{snap.snapshot_id}", status_code=303)

    @app.get("/snapshots/{snapshot_id}", response_class=HTMLResponse)
    def snapshot_page(request: Request, snapshot_id: str) -> HTMLResponse:
        p = fed_user(request)
        wave = fed.wave()
        with db.session() as s:
            snap = s.get(SnapshotRow, snapshot_id)
            if snap is None:
                raise HTTPException(404, "snapshot not found")
            s.expunge(snap)
        expired = as_utc(snap.expires_at) <= utcnow()
        approvers = fed.approvers(snapshot_id)
        return render(
            request,
            "fed_snapshot.html",
            f"Snapshot v{snap.version}",
            snap=snap,
            wave=wave,
            decisions=fed.decisions(snapshot_id),
            expired=expired,
            is_current=wave.current_snapshot_id == snapshot_id,
            can_decide=p.has_role("Federation.CAB") and not p.is_agent,
            is_creator=snap.created_by == p.oid,
            approvers=approvers,
            quorum=int(snap.payload.get("cab_quorum", fed.quorum)),
            already_approved=p.oid in approvers,
            next=next_step(p, fed.wave_status()[0].value, snap) if wave.current_snapshot_id == snapshot_id else None,
            names={x["participant_id"]: x["display_name"] for x in participants()},
        )

    @app.post("/snapshots/{snapshot_id}/decision")
    def decide(request: Request, snapshot_id: str, version: int = Form(...), digest: str = Form(...), outcome: str = Form(...), reason: str = Form(...)) -> Any:
        p = principal_from_request(request)
        if p.kind == "anonymous":
            raise HTTPException(401, "authentication required")
        try:
            fed.decide(p, snapshot_id, version, digest, outcome, reason)
        except DecisionRejected as exc:
            raise HTTPException(
                409 if exc.reason.value in ("StaleVersion", "SnapshotInvalidated", "SnapshotExpired", "NotReady", "CriteriaMismatch") else 403, f"{exc.reason.value}: {exc.detail}"
            ) from exc
        return RedirectResponse(f"{request.scope.get('root_path', '')}/snapshots/{snapshot_id}", status_code=303)

    @app.post("/api/snapshots/{snapshot_id}/decision")
    def api_decide(request: Request, snapshot_id: str, body: dict[str, Any]) -> dict[str, Any]:
        p = principal_from_request(request)
        if p.kind == "anonymous":
            raise HTTPException(401, "authentication required")
        try:
            version, snapshot_digest, outcome = int(body["version"]), str(body["digest"]), str(body["outcome"])
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(422, "version, digest and outcome are required") from exc
        try:
            row = fed.decide(p, snapshot_id, version, snapshot_digest, outcome, str(body.get("reason", "")))
        except DecisionRejected as exc:
            raise HTTPException(403 if exc.reason.value in ("AgentApproval", "RoleDenied", "SelfApproval", "DuplicateApproval", "HumanRequired") else 409, exc.reason.value) from exc
        with db.session() as s:
            current = s.get(SnapshotRow, snapshot_id)
            status = current.status if current is not None else None
            quorum = int(current.payload.get("cab_quorum", fed.quorum)) if current is not None else fed.quorum
        return {"decision_id": row.decision_id, "outcome": row.outcome, "snapshot_status": status, "approvals": len(fed.approvers(snapshot_id)), "quorum": quorum}

    @app.get("/monitor", response_class=HTMLResponse)
    def monitor(request: Request) -> HTMLResponse:
        p = fed_user(request)
        now = utcnow()
        with db.session() as s:
            alerts = list(s.scalars(select(AlertRow).order_by(AlertRow.recorded_at.desc()).limit(50)))
            hbs = list(s.scalars(select(Heartbeat)))
            mdec = list(s.scalars(select(MonitorDecisionRow).order_by(MonitorDecisionRow.created_at.desc()).limit(20)))
            notes = {n.alert_id: n for n in s.scalars(select(NotificationRow))}
            mon_hb = s.get(MonitorState, "monitor_heartbeat")
            for o in alerts + hbs + mdec + list(notes.values()):
                s.expunge(o)
            mon_hb_at = mon_hb.value.get("at") if mon_hb else None
        part_names = {x["participant_id"]: x["display_name"] for x in participants()}
        fresh = []
        limit = get_settings().freshness_limit_s
        for x in participants():
            hb = next((h for h in hbs if h.participant_id == x["participant_id"]), None)
            age = (now - as_utc(hb.last_received_at)).total_seconds() if hb else None
            fresh.append({"name": x["display_name"], "age": age, "status": "Unknown" if age is None or age > limit else "Fresh", "seq": hb.last_seq if hb else None})
        return render(
            request,
            "fed_monitor.html",
            "Cutover monitoring",
            alerts=alerts,
            fresh=fresh,
            decisions=mdec,
            notes=notes,
            wave=fed.wave(),
            names=part_names,
            monitor_heartbeat=mon_hb_at,
            monitor_fresh=mon_hb_at is not None and (now - as_utc(datetime.fromisoformat(mon_hb_at))).total_seconds() <= limit,
            limit=limit,
            can_decide=p.has_role("Federation.CAB") and not p.is_agent,
        )

    @app.post("/alerts/{alert_id}/decision")
    def alert_decision(request: Request, alert_id: str, option: str = Form(...), reason: str = Form(...)) -> Any:
        p = require_human(request, role="Federation.CAB")
        try:
            record_monitor_decision(db, alert_id, p, option, reason)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except (KeyError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from exc
        return RedirectResponse(f"{request.scope.get('root_path', '')}/monitor", status_code=303)

    @app.get("/audit", response_class=HTMLResponse)
    def audit(request: Request) -> HTMLResponse:
        fed_user(request)
        with db.session() as s:
            rows = list(s.scalars(select(FedAudit).order_by(FedAudit.at.desc()).limit(100)))
            for r in rows:
                s.expunge(r)
        return render(request, "audit.html", "Federation audit log", rows=rows)

    # ------------------------------------------------------------ ingest / control APIs (bank identities)

    @app.post("/api/ingest/receipts")
    def api_receipt(request: Request, env: SignedEnvelope) -> dict[str, Any]:
        p = principal_from_request(request)
        sender = _ingest_participant(p)
        try:
            row = fed.ingest_receipt(env, sender, p)
        except DecisionRejected as exc:
            raise HTTPException(403, exc.reason.value) from exc
        return {"receipt_id": row.receipt_id}

    @app.post("/api/ingest/receipts/{receipt_id}/revoke")
    def api_revoke(request: Request, receipt_id: str) -> dict[str, Any]:
        p = principal_from_request(request)
        return {"revoked": fed.revoke_receipt(receipt_id, _ingest_participant(p), p)}

    @app.post("/api/ingest/metrics")
    def api_metrics(request: Request, w: SharedMetricWindow) -> dict[str, Any]:
        p = principal_from_request(request)
        sender = _ingest_participant(p)
        if w.participant_id != sender:
            raise HTTPException(403, "ScopeDenied")
        return {"ingested": ingest_window(db, w)}

    @app.get("/api/control/waves")
    def api_control(request: Request) -> dict[str, Any]:
        p = principal_from_request(request)
        if not (p.roles & FED_ROLES or any(r.startswith("Ingest.") for r in p.roles)):
            raise HTTPException(403, "role required")
        return fed.control_info()

    @app.get("/api/control/evidence/{receipt_id}")
    def api_evidence_control(request: Request, receipt_id: str) -> Any:
        p = principal_from_request(request)
        try:
            return fed.evidence_control(receipt_id, _ingest_participant(p)).model_dump(mode="json")
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc

    @app.get("/api/readiness")
    def api_readiness(request: Request) -> dict[str, Any]:
        fed_user(request)
        readiness, statuses = fed.wave_status()
        return {
            "readiness": readiness.value,
            "participants": [{"participant_id": s.participant_id, "readiness": s.readiness.value, "reasons": s.reasons} for s in statuses],
            "wave": fed.control_info(),
        }

    @app.get("/api/alerts")
    def api_alerts(request: Request) -> list[dict[str, Any]]:
        fed_user(request)
        with db.session() as s:
            return [
                {
                    "alert_id": a.alert_id,
                    "rule_id": a.rule_id,
                    "severity": a.severity,
                    "target": a.target,
                    "status": a.status,
                    "event_time": a.event_time,
                    "condition_met_at": a.condition_met_at,
                    "recorded_at": a.recorded_at,
                    "detection_latency_ms": round((as_utc(a.recorded_at) - as_utc(a.condition_met_at)).total_seconds() * 1000, 1),
                    "explanation_status": a.explanation_status,
                }
                for a in s.scalars(select(AlertRow).order_by(AlertRow.recorded_at.desc()).limit(200))
            ]

    return app
