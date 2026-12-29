"""Cutover monitor (US-15/16, NFR-05/06). Deterministic rules decide; the LLM (A4, L2) only explains.

- Windows are de-duplicated by event_id at ingest, evaluated in seq order; gaps and suppressed/zero-denominator
  windows produce Unknown, never "normal".
- Heartbeat staleness > freshness limit -> Unknown within one loop tick (1 s).
- Alerts are unique per (rule, target, window) and persisted before any notification or explanation.
- Recommendations are derived from state: after the (simulated) irreversible point, a plain rollback is not offered.
- Nothing here can execute production actions; options are recorded human decisions only.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import false, select, update
from sqlalchemy.exc import IntegrityError

from factory import obs
from factory.canonical import as_utc, digest, new_id, utcnow
from factory.contracts import SharedMetricWindow
from factory.db import AlertRow, Database, Heartbeat, MetricWindowRow, MonitorDecisionRow, MonitorState, NotificationRow, SnapshotRow, WaveRow
from factory.federation.service import expire_snapshots

IRREVERSIBLE_AFTER = timedelta(seconds=60)


@dataclass
class Rules:
    version: str
    freshness_limit_s: float
    reject_threshold: float
    reject_consecutive: int
    sha256: str = ""

    @classmethod
    def load(cls, kit_dir: Path) -> Rules:
        data = json.loads((kit_dir / "rules" / "monitor-rules.json").read_text())
        rej = next(r for r in data["rules"] if r["rule_id"] == "MON-REJ-01")
        return cls(data["version"], float(data["freshness_limit_s"]), float(rej["threshold"]), int(rej["consecutive"]), digest(data))


def ingest_window(db: Database, w: SharedMetricWindow) -> bool:
    """Idempotent ingest. Returns False for duplicates."""
    now = utcnow()
    try:
        with db.session() as s:
            if s.get(MetricWindowRow, w.event_id) is not None:
                return False
            s.add(
                MetricWindowRow(
                    event_id=w.event_id,
                    participant_id=w.participant_id,
                    seq=w.seq,
                    window_start=w.window_start,
                    window_end=w.window_end,
                    event_time=w.event_time,
                    collected_time=w.collected_time,
                    received_at=now,
                    payload=w.model_dump(mode="json"),
                )
            )
            hb = s.get(Heartbeat, w.participant_id)
            if hb is None:
                s.add(Heartbeat(participant_id=w.participant_id, last_event_time=w.event_time, last_received_at=now, last_seq=w.seq))
            else:
                hb.last_received_at = now
                if w.seq > hb.last_seq:
                    hb.last_seq = w.seq
                    hb.last_event_time = w.event_time
    except IntegrityError:
        return False
    return True


def options_for(severity: str, irreversible: bool, rule_id: str | None = None) -> list[dict[str, Any]]:
    if rule_id == "MON-CRIT-01":
        opts = [
            {"option": "HoldUntilCriteriaReapproved", "label": "Hold the wave until CAB re-approves the rollback criteria in force", "available": True},
            {"option": "Continue", "label": "Continue under criteria CAB did not approve", "available": False, "why_not": "only the rollback criteria frozen in the approved snapshot may be applied"},
        ]
        for o in opts:
            o["executable_by_product"] = False
        return opts
    if severity == "Unknown":
        return [
            {"option": "HoldUntilDataRestored", "label": "Hold the wave until monitoring data is restored", "available": True},
            {"option": "ContactParticipant", "label": "Contact participant operations to restore telemetry", "available": True},
            {"option": "Continue", "label": "Continue as normal", "available": False, "why_not": "Unknown is never treated as normal"},
        ]
    opts = [{"option": "Hold", "label": "Hold new submissions in the wave", "available": True}]
    if irreversible:
        opts += [
            {"option": "Rollback", "label": "Roll back to the legacy gateway", "available": False, "why_not": "simulated settlement finality passed: payments cannot simply be reversed"},
            {"option": "ReconcileForwardFix", "label": "Reconcile settled payments and forward-fix", "available": True},
            {"option": "EscalateRailOperator", "label": "Escalate to the rail operator", "available": True},
        ]
    else:
        opts += [
            {"option": "Rollback", "label": "Roll back to the legacy gateway (executed outside this product by bank operations)", "available": True},
            {"option": "ContinueWatch", "label": "Continue with heightened monitoring", "available": True},
        ]
    for o in opts:
        o["executable_by_product"] = False
    return opts


class MonitorEngine:
    def __init__(self, db: Database, kit_dir: Path, participants: list[str], explainer: Any | None = None) -> None:
        self.db = db
        self.rules = Rules.load(kit_dir)
        self.readiness_policy = json.loads((kit_dir / "rules" / "readiness-policy.json").read_text())
        self.participants = participants
        self.explainer = explainer

    # ---------------------------------------------------------------- loop

    def tick(self, now: datetime | None = None) -> list[str]:
        now = now or utcnow()
        expire_snapshots(self.db, self.readiness_policy, now)
        created: list[str] = []
        wave = self._wave()
        active = wave is not None and wave.status in ("Approved", "InCutover", "Suspended")
        if wave is not None and active:
            problem = self._criteria_problem(wave)
            if problem is not None:
                # The monitor may only apply the rollback criteria CAB approved; anything else is Unknown, never normal.
                created += self._alert("MON-CRIT-01", "Unknown", f"wave:{wave.wave_id}"[:64], f"criteria:{problem['reason']}:{wave.current_snapshot_id}"[:64], problem, now, now)
                if wave.status != "Suspended":
                    self._set_wave(status="Suspended")
                wave = self._wave()
        if wave is not None and wave.status == "Approved":
            self._set_wave(status="InCutover", started=now)
        if wave is not None and active:
            started = self._state("cutover_started_at")
            if started and not wave.irreversible_point_passed and now - datetime.fromisoformat(started["at"]) >= IRREVERSIBLE_AFTER:
                self._set_wave(irreversible=True)
        if active:
            created += self._evaluate_freshness(now)
        created += self._evaluate_windows()
        if wave is not None and active:
            with self.db.session() as session:
                open_alert = session.scalar(select(AlertRow.alert_id).where(AlertRow.status == "Open").limit(1))
            if open_alert is not None:
                self._set_wave(status="Suspended")
        self._deliver_notifications()
        self._heartbeat(now)
        return created

    def _heartbeat(self, now: datetime) -> None:
        with self.db.session() as s:
            st = s.get(MonitorState, "monitor_heartbeat")
            if st is None:
                s.add(MonitorState(key="monitor_heartbeat", value={"at": now.isoformat()}, updated_at=now))
            else:
                st.value = {"at": now.isoformat()}
                st.updated_at = now

    def _state(self, key: str) -> dict[str, Any] | None:
        with self.db.session() as s:
            st = s.get(MonitorState, key)
            return dict(st.value) if st else None

    def _criteria_problem(self, wave: WaveRow) -> dict[str, Any] | None:
        with self.db.session() as s:
            snap = s.get(SnapshotRow, wave.current_snapshot_id) if wave.current_snapshot_id else None
            frozen = dict((snap.payload or {}).get("rollback_criteria") or {}) if snap is not None else {}
        if not frozen.get("sha256"):
            return {"reason": "not_frozen", "in_force_version": self.rules.version}
        if frozen["sha256"] != self.rules.sha256:
            return {
                "reason": "mismatch",
                "frozen_version": frozen.get("version"),
                "frozen_sha256": frozen["sha256"][:16],
                "in_force_version": self.rules.version,
                "in_force_sha256": self.rules.sha256[:16],
            }
        return None

    def _wave(self) -> WaveRow | None:
        with self.db.session() as s:
            w = s.scalars(select(WaveRow).order_by(WaveRow.updated_at.desc())).first()
            if w is not None:
                s.expunge(w)
            return w

    def _set_wave(self, status: str | None = None, started: datetime | None = None, irreversible: bool | None = None) -> None:
        with self.db.session() as s:
            w = s.scalars(select(WaveRow).order_by(WaveRow.updated_at.desc())).first()
            if w is None:
                return
            if status and w.status != status:
                w.status = status
                w.state_version += 1
            if irreversible is not None:
                w.irreversible_point_passed = irreversible
                if irreversible:
                    for alert in s.scalars(select(AlertRow).where(AlertRow.status == "Open")):
                        alert.recommendation = {**(alert.recommendation or {}), "options": options_for(alert.severity, True, alert.rule_id), "irreversible_point_passed": True}
            w.updated_at = utcnow()
            if started is not None and s.get(MonitorState, "cutover_started_at") is None:
                s.add(MonitorState(key="cutover_started_at", value={"at": started.isoformat(), "wave_id": w.wave_id}))

    # ---------------------------------------------------------------- rules

    def _evaluate_windows(self) -> list[str]:
        """Batch evaluation: one read, one state load, one bulk update per tick (keeps p95 latency flat under load)."""
        with self.db.session() as s:
            rows = list(s.scalars(select(MetricWindowRow).where(MetricWindowRow.processed == false()).order_by(MetricWindowRow.participant_id, MetricWindowRow.seq).limit(5000)))
            for r in rows:
                s.expunge(r)
            if not rows:
                return []
            keys = {f"streak:{r.participant_id}" for r in rows} | {f"seq:{r.participant_id}" for r in rows}
            state = {st.key: dict(st.value) for st in s.scalars(select(MonitorState).where(MonitorState.key.in_(keys)))}
        pending: list[tuple[str, str, str, str, dict[str, Any], datetime, datetime]] = []
        for r in rows:
            w = SharedMetricWindow.model_validate(r.payload)
            key = w.window_start.isoformat()
            p = w.participant_id
            seq_state = state.setdefault(f"seq:{p}", {"last": None})
            if seq_state["last"] is not None and w.seq > seq_state["last"] + 1:
                pending.append(
                    (
                        "MON-DATA-01",
                        "Unknown",
                        p,
                        f"gap:{seq_state['last'] + 1}-{w.seq - 1}",
                        {"reason": "sequence_gap", "missing_from": seq_state["last"] + 1, "missing_to": w.seq - 1},
                        w.event_time,
                        r.received_at,
                    )
                )
            seq_state["last"] = max(seq_state["last"] or 0, w.seq)
            streak = state.setdefault(f"streak:{p}", {"count": 0, "last_seq": None, "rates": []})
            counts = (w.sent_count, w.unexpected_reject_count, w.loss_count, w.duplicate_count, w.integrity_anomaly_count)
            reason = None
            if w.suppressed or w.missing:
                reason = "suppressed" if w.suppressed else "missing"
            elif any(count is None for count in counts):
                reason = "missing_count"
            elif any(count < 0 for count in counts if count is not None):
                reason = "invalid_count"
            elif w.rule_version != self.rules.version or w.schema_version != "smw/1":
                reason = "unsupported_version"
            if reason is not None or not w.sent_count:
                pending.append(("MON-DATA-01", "Unknown", p, key, {"reason": reason or "zero_denominator", "seq": w.seq}, w.event_time, r.received_at))
                streak.update(count=0, last_seq=None, rates=[])
                continue
            integrity = (w.loss_count or 0) + (w.duplicate_count or 0) + (w.integrity_anomaly_count or 0)
            if integrity > 0:
                pending.append(
                    ("MON-INT-01", "Hold", p, key, {"loss": w.loss_count, "duplicates": w.duplicate_count, "integrity": w.integrity_anomaly_count, "seq": w.seq}, w.event_time, r.received_at)
                )
            rate = (w.unexpected_reject_count or 0) / w.sent_count
            contiguous = streak["last_seq"] is None or w.seq == streak["last_seq"] + 1
            if rate > self.rules.reject_threshold:
                streak["count"] = (streak["count"] + 1) if contiguous else 1
                streak["rates"] = ([*streak["rates"], round(rate, 4)] if contiguous else [round(rate, 4)])[-self.rules.reject_consecutive :]
            else:
                streak.update(count=0, rates=[])
            streak["last_seq"] = w.seq
            if streak["count"] >= self.rules.reject_consecutive:
                pending.append(
                    (
                        "MON-REJ-01",
                        "Hold",
                        p,
                        key,
                        {"rates": list(streak["rates"]), "threshold": self.rules.reject_threshold, "consecutive": streak["count"], "seq": w.seq},
                        w.event_time,
                        r.received_at,
                    )
                )
        created: list[str] = []
        for args in pending:
            created += self._alert(*args)
        with self.db.session() as s:
            s.execute(update(MetricWindowRow).where(MetricWindowRow.event_id.in_([r.event_id for r in rows])).values(processed=True))
            existing = {st.key: st for st in s.scalars(select(MonitorState).where(MonitorState.key.in_(list(state))))}
            for k, v in state.items():
                if k in existing:
                    existing[k].value = v
                    existing[k].updated_at = utcnow()
                else:
                    s.add(MonitorState(key=k, value=v))
        return created

    def _evaluate_freshness(self, now: datetime) -> list[str]:
        created = []
        with self.db.session() as s:
            hbs = {h.participant_id: (as_utc(h.last_received_at), h.last_seq) for h in s.scalars(select(Heartbeat))}
        started = self._state("cutover_started_at")
        for p in self.participants:
            last = hbs.get(p)
            ref = last[0] if last else (datetime.fromisoformat(started["at"]) if started else None)
            if ref is None:
                continue
            stale = (now - ref).total_seconds()
            if stale > self.rules.freshness_limit_s:
                created += self._alert(
                    "MON-FRESH-01",
                    "Unknown",
                    p,
                    f"stale-since:{ref.isoformat()}",
                    {"stale_seconds": round(stale, 1), "limit_s": self.rules.freshness_limit_s},
                    ref,
                    ref + timedelta(seconds=self.rules.freshness_limit_s),
                )
        return created

    def _alert(self, rule_id: str, severity: str, target: str, window_key: str, facts: dict[str, Any], event_time: datetime, condition_met_at: datetime) -> list[str]:
        wave = self._wave()
        irreversible = bool(wave and wave.irreversible_point_passed)
        recommendation = {
            "options": options_for(severity, irreversible, rule_id),
            "irreversible_point_passed": irreversible,
            "basis": {"rule_id": rule_id, "rule_version": self.rules.version, "window": window_key},
        }
        with self.db.session() as s:
            open_alert = s.scalars(select(AlertRow).where(AlertRow.rule_id == rule_id, AlertRow.target == target, AlertRow.status == "Open")).first()
            if open_alert is not None:
                # Duplicate suppression: one open alert per (rule, target); later windows only extend its facts.
                open_alert.facts = {**open_alert.facts, "last_window": window_key, "repeats": int(open_alert.facts.get("repeats", 0)) + 1}
                return []
        alert_id = new_id("alrt")
        recorded = utcnow()
        try:
            with self.db.session() as s:
                s.add(
                    AlertRow(
                        alert_id=alert_id,
                        rule_id=rule_id,
                        target=target,
                        window_key=window_key[:64],
                        severity=severity,
                        facts=facts,
                        rule_version=self.rules.version,
                        event_time=event_time,
                        condition_met_at=condition_met_at,
                        recorded_at=recorded,
                        recommendation=recommendation,
                        explanation_status="Pending" if self.explainer else "NotConfigured",
                    )
                )
                s.add(NotificationRow(alert_id=alert_id, channel="log"))
        except IntegrityError:
            return []  # duplicate (rule, target, window): suppressed
        latency_ms = (recorded - as_utc(condition_met_at)).total_seconds() * 1000
        obs.event("monitor.alert", rule_id=rule_id, severity=severity, target=target, detection_latency_ms=round(latency_ms, 1))
        obs.alerts_counter.add(1, {"rule": rule_id, "severity": severity})
        obs.detection_latency.record(latency_ms, {"rule": rule_id})
        if self.explainer is not None:
            threading.Thread(target=self._explain, args=(alert_id,), daemon=True).start()
        return [alert_id]

    def _explain(self, alert_id: str) -> None:
        with self.db.session() as s:
            a = s.get(AlertRow, alert_id)
            if a is None:
                return
            facts = {"rule_id": a.rule_id, "severity": a.severity, "target": a.target, "facts": a.facts, "recommendation": a.recommendation}
        try:
            assert self.explainer is not None
            text, ok = self.explainer(facts)
            status = "Generated" if ok else "Rejected"
        except Exception:
            text, status = None, "Unavailable"
        with self.db.session() as s:
            a = s.get(AlertRow, alert_id)
            if a is not None:
                a.explanation = text
                a.explanation_status = status

    def _deliver_notifications(self) -> None:
        with self.db.session() as s:
            for n in s.scalars(select(NotificationRow).where(NotificationRow.status.in_(["Pending", "Failed"])).limit(20)):
                if n.attempts >= 5:
                    continue
                n.attempts += 1
                try:
                    obs.event("monitor.notification", alert_id=n.alert_id, channel=n.channel)
                    n.status = "Delivered"
                except Exception as exc:  # pragma: no cover - log channel cannot fail locally
                    n.status = "Failed"
                    n.last_error = type(exc).__name__


def record_monitor_decision(db: Database, alert_id: str, actor: Any, option: str, reason: str) -> MonitorDecisionRow:
    if actor.is_agent or not actor.has_role("Federation.CAB"):
        obs.event("security.denied", action="monitor.decision", actor_type=actor.kind)
        raise PermissionError("CAB human decision required")
    if not reason.strip():
        raise ValueError("a reason is required")
    with db.session() as s:
        a = s.get(AlertRow, alert_id)
        if a is None:
            raise KeyError(alert_id)
        if a.status != "Open":
            raise ValueError("alert already decided")
        wave = s.scalars(select(WaveRow).order_by(WaveRow.updated_at.desc())).first()
        irreversible = bool((wave and wave.irreversible_point_passed) or (a.recommendation or {}).get("irreversible_point_passed"))
        valid = {option["option"] for option in options_for(a.severity, irreversible, a.rule_id) if option["available"]}
        if option not in valid:
            raise ValueError("option not available for this alert")
        claimed = s.execute(update(AlertRow).where(AlertRow.alert_id == alert_id, AlertRow.status == "Open").values(status="Decided").returning(AlertRow.alert_id)).scalar_one_or_none()
        if claimed is None:
            raise ValueError("alert already decided")
        row = MonitorDecisionRow(decision_id=new_id("mdec"), alert_id=alert_id, decided_by=actor.oid, decided_by_name=actor.name, option=option, reason=reason[:2000])
        s.add(row)
    obs.event("monitor.decision", alert_id=alert_id, option=option)
    return row
