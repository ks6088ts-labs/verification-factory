"""Federation control plane (US-13/14): signed receipts, readiness, frozen wave snapshots and CAB decisions.

The federation only ever stores allow-listed receipts and metric windows. Approval binds to a snapshot digest
and version; any change (new receipt, revocation, expiry) invalidates it. Approval requires a human CAB member
who did not create the snapshot; agent / application identities can never approve.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select, true

from factory import obs
from factory.auth import Principal
from factory.canonical import as_utc, digest, new_id, utcnow
from factory.config import get_settings
from factory.contracts import ClosureControl, DecisionControl, Readiness, Reason, SharedReadinessReceipt, SignedEnvelope
from factory.db import AlertRow, Database, DecisionRow, FedAudit, MetricWindowRow, MonitorDecisionRow, ReceiptRow, SnapshotRow, WaveRow
from factory.signing import TrustRegistry
from verigate.governance import combine

DEFAULT_WAVE = "W-DEMO-01"


def rollback_criteria(kit_dir: Path) -> dict[str, Any]:
    """The pre-agreed rollback/hold criteria (monitor rules) that CAB approves together with the wave."""
    data = json.loads((kit_dir / "rules" / "monitor-rules.json").read_text())
    return {"version": data["version"], "sha256": digest(data), "rule_ids": [r["rule_id"] for r in data["rules"]], "freshness_limit_s": data["freshness_limit_s"]}


def expire_snapshots(db: Database, policy: dict[str, Any], now: datetime | None = None) -> int:
    expired_count = 0
    now = now or utcnow()
    max_age = timedelta(hours=policy["receipt_max_age_hours"])
    with db.session() as session:
        for snapshot in session.scalars(select(SnapshotRow).where(SnapshotRow.status.in_(["Open", "Approved", "Held"]))):
            reason = "EXPIRED" if as_utc(snapshot.expires_at) <= now else None
            if reason is None:
                for participant in snapshot.payload["participants"]:
                    if participant["receipt_id"] is None:
                        continue
                    receipt = session.get(ReceiptRow, participant["receipt_id"])
                    if receipt is None or receipt.revoked:
                        reason = "RECEIPT_CHANGED"
                        break
                    payload = SharedReadinessReceipt.model_validate(receipt.payload)
                    if as_utc(payload.expires_at) <= now or as_utc(payload.issued_at) <= now - max_age:
                        reason = "RECEIPT_EXPIRED"
                        break
            if reason is None:
                continue
            snapshot.status = "Invalidated"
            snapshot.status_reason = reason
            for decision in session.scalars(select(DecisionRow).where(DecisionRow.snapshot_id == snapshot.snapshot_id, DecisionRow.valid == true())):
                decision.valid = False
                decision.invalidated_reason = reason
            wave = session.get(WaveRow, snapshot.wave_id)
            if wave is not None and wave.current_snapshot_id == snapshot.snapshot_id:
                wave.status = "Suspended" if wave.status in ("InCutover", "Suspended") else "Planning"
                wave.state_version += 1
                wave.updated_at = now
            session.add(FedAudit(actor="system", actor_type="system", action="snapshot.expire", target=snapshot.snapshot_id, outcome="ok", reason=reason))
            expired_count += 1
    return expired_count


class DecisionRejected(PermissionError):
    def __init__(self, reason: Reason, detail: str = "") -> None:
        super().__init__(f"{reason.value}: {detail}")
        self.reason = reason
        self.detail = detail


@dataclass
class ParticipantStatus:
    participant_id: str
    display_name: str
    readiness: Readiness
    reasons: list[str]
    receipt_id: str | None
    mandatory: str
    drill: str
    review: str
    freshness: str
    receipt: dict[str, Any] | None


class Federation:
    def __init__(self, db: Database, kit_dir: Path, trust: TrustRegistry, kid_to_participant: dict[str, str], participants: list[dict[str, str]]) -> None:
        self.db = db
        self.kit_dir = kit_dir
        self.policy = json.loads((kit_dir / "rules" / "readiness-policy.json").read_text())
        self.quorum = int(self.policy["cab_quorum"])
        if self.quorum < 1:
            raise ValueError("cab_quorum must be at least 1")
        self.kit_version = json.loads((kit_dir / "KIT.json").read_text())["version"]
        self.trust = trust
        self.kid_to_participant = kid_to_participant
        self.participants = participants
        with db.session() as s:
            if s.get(WaveRow, DEFAULT_WAVE) is None:
                s.add(WaveRow(wave_id=DEFAULT_WAVE, name="Demo wave 1 (all participants, synthetic)"))

    def _audit(self, actor: Principal, action: str, target: str, outcome: str, reason: str | None = None) -> None:
        with self.db.session() as s:
            s.add(FedAudit(actor=actor.oid, actor_type=actor.kind, action=action, target=target, outcome=outcome, reason=reason))
        if outcome != "ok":
            obs.event("security.denied", action=action, target=target, reason=reason, actor_type=actor.kind)
            obs.denials.add(1, {"action": action})

    # ---------------------------------------------------------------- receipts

    def ingest_receipt(self, env: SignedEnvelope, sender_participant: str | None, actor: Principal) -> ReceiptRow:
        result = self.trust.verify(env)
        if not result.ok:
            self._audit(actor, "receipt.ingest", env.kid[:60], "rejected", (result.reason or Reason.SIGNATURE_INVALID).value)
            raise DecisionRejected(result.reason or Reason.SIGNATURE_INVALID)
        receipt = SharedReadinessReceipt.model_validate(env.payload)
        signer_participant = self.kid_to_participant.get(env.kid)
        if signer_participant != receipt.participant_id or (sender_participant and sender_participant != receipt.participant_id):
            self._audit(actor, "receipt.ingest", receipt.receipt_id, "rejected", Reason.SCOPE_DENIED.value)
            raise DecisionRejected(Reason.SCOPE_DENIED, "receipt participant does not match signer/sender")
        with self.db.session() as s:
            if s.get(ReceiptRow, receipt.receipt_id) is not None:
                return s.get(ReceiptRow, receipt.receipt_id)  # type: ignore[return-value]
            row = ReceiptRow(receipt_id=receipt.receipt_id, participant_id=receipt.participant_id, payload=env.payload, kid=env.kid, signature=env.signature, expires_at=receipt.expires_at)
            s.add(row)
        self._invalidate_snapshots(f"new receipt for {receipt.participant_id}", participant=receipt.participant_id)
        self._audit(actor, "receipt.ingest", receipt.receipt_id, "ok")
        obs.event("federation.receipt", participant=receipt.participant_id, readiness=receipt.readiness.value)
        return row

    def revoke_receipt(self, receipt_id: str, sender_participant: str, actor: Principal) -> bool:
        with self.db.session() as s:
            row = s.get(ReceiptRow, receipt_id)
            if row is None or row.participant_id != sender_participant:
                return False
            row.revoked = True
        self._invalidate_snapshots(f"receipt {receipt_id} revoked", participant=sender_participant)
        self._audit(actor, "receipt.revoke", receipt_id, "ok")
        return True

    def latest_receipt(self, participant_id: str) -> ReceiptRow | None:
        with self.db.session() as s:
            row = s.scalars(select(ReceiptRow).where(ReceiptRow.participant_id == participant_id).order_by(ReceiptRow.received_at.desc())).first()
            if row is not None:
                s.expunge(row)
            return row

    # ---------------------------------------------------------------- readiness

    def participant_status(self, p: dict[str, str]) -> ParticipantStatus:
        row = self.latest_receipt(p["participant_id"])
        now = utcnow()
        if row is None:
            return ParticipantStatus(p["participant_id"], p["display_name"], Readiness.UNKNOWN, ["RECEIPT_MISSING"], None, "no data", "no data", "no data", "missing", None)
        env = SignedEnvelope(payload=row.payload, kid=row.kid, signature=row.signature)
        sig_ok = self.trust.verify(env).ok
        r = SharedReadinessReceipt.model_validate(row.payload)
        reasons = list(r.reason_codes)
        unknown = bool(reasons) or r.readiness == Readiness.UNKNOWN
        if r.readiness != Readiness.READY and not reasons:
            reasons.append("RECEIPT_UNKNOWN" if r.readiness == Readiness.UNKNOWN else "RECEIPT_NOT_READY")
        if r.kit_version != self.kit_version:
            reasons.append("KIT_VERSION_MISMATCH")
            unknown = True
        if not sig_ok:
            reasons.append("SIGNATURE_INVALID")
            unknown = True
        if row.revoked:
            reasons.append("RECEIPT_REVOKED")
            unknown = True
        max_age = timedelta(hours=self.policy["receipt_max_age_hours"])
        fresh = as_utc(r.expires_at) > now and now - max_age < as_utc(r.issued_at) <= now
        if not fresh:
            reasons.append("RECEIPT_EXPIRED")
            unknown = True
        counts = (r.mandatory_total, r.mandatory_executed, r.mandatory_passed, r.mandatory_failed, r.mandatory_undetermined)
        if (
            min(counts) < 0
            or r.mandatory_passed + r.mandatory_failed + r.mandatory_undetermined != r.mandatory_total
            or not 0 <= r.mandatory_passed + r.mandatory_failed <= r.mandatory_executed <= r.mandatory_total
        ):
            reasons.append("MANDATORY_COUNTS_INVALID")
            unknown = True
        if r.mandatory_total == 0 or r.mandatory_undetermined > 0 or r.mandatory_executed < r.mandatory_total:
            reasons.append("MANDATORY_UNDETERMINED")
            unknown = True
        failed = r.readiness == Readiness.NOT_READY
        if r.mandatory_failed > 0:
            reasons.append("MANDATORY_FAILED")
            failed = True
        if r.drill_passed is None:
            reasons.append("DRILL_MISSING")
            unknown = True
        elif not r.drill_passed:
            reasons.append("DRILL_FAILED")
            failed = True
        if not r.review_accepted:
            if "REVIEW_REJECTED" in r.reason_codes:
                reasons.append("REVIEW_REJECTED")
                failed = True
            else:
                reasons.append("REVIEW_PENDING")  # not yet done is Unknown, never Ready
                unknown = True
        readiness = Readiness.NOT_READY if failed else Readiness.UNKNOWN if unknown else Readiness.READY
        return ParticipantStatus(
            p["participant_id"],
            p["display_name"],
            readiness,
            list(dict.fromkeys(reasons)),
            r.receipt_id,
            f"{r.mandatory_passed}/{r.mandatory_total} passed, {r.mandatory_failed} failed, {r.mandatory_undetermined} undetermined",
            "passed" if r.drill_passed else "failed" if r.drill_passed is False else "not run",
            "accepted" if r.review_accepted else "not accepted",
            "valid" if fresh and not row.revoked else "expired/revoked",
            r.model_dump(mode="json"),
        )

    def wave_status(self) -> tuple[Readiness, list[ParticipantStatus]]:
        statuses = [self.participant_status(p) for p in self.participants]
        # NotReady dominates, then Unknown; no participants is Unknown (verigate readiness semantics, ADR-I11).
        return Readiness(combine(s.readiness.value for s in statuses)), statuses

    # ---------------------------------------------------------------- snapshots and decisions

    def wave(self, wave_id: str = DEFAULT_WAVE) -> WaveRow:
        self.expire_snapshots()
        with self.db.session() as s:
            w = s.get(WaveRow, wave_id)
            assert w is not None
            s.expunge(w)
            return w

    def create_snapshot(self, actor: Principal, wave_id: str = DEFAULT_WAVE, expected_state_version: int | None = None) -> SnapshotRow:
        if actor.is_agent:
            self._audit(actor, "snapshot.create", wave_id, "rejected", Reason.HUMAN_REQUIRED.value)
            raise DecisionRejected(Reason.HUMAN_REQUIRED, "agent or application identities cannot freeze snapshots")
        if not actor.has_role("Federation.PMO"):
            self._audit(actor, "snapshot.create", wave_id, "rejected", Reason.ROLE_DENIED.value)
            raise DecisionRejected(Reason.ROLE_DENIED, "PMO role required")
        readiness, statuses = self.wave_status()
        with self.db.session() as s:
            wave = s.get(WaveRow, wave_id)
            assert wave is not None
            if expected_state_version is not None and wave.state_version != expected_state_version:
                raise DecisionRejected(Reason.STALE_VERSION, "wave changed since the page was loaded")
            last = s.scalars(select(SnapshotRow).where(SnapshotRow.wave_id == wave_id).order_by(SnapshotRow.version.desc())).first()
            version = (last.version + 1) if last else 1
            for old in s.scalars(select(SnapshotRow).where(SnapshotRow.wave_id == wave_id, SnapshotRow.status.in_(["Open", "Approved", "Held"]))):
                old.status = "Invalidated"
                old.status_reason = "SUPERSEDED"
                for d in s.scalars(select(DecisionRow).where(DecisionRow.snapshot_id == old.snapshot_id, DecisionRow.valid == true())):
                    d.valid = False
                    d.invalidated_reason = "SUPERSEDED"
            now = utcnow()
            demo = get_settings().factory_demo_single_user
            payload = {
                "wave_id": wave_id,
                "version": version,
                "policy_version": self.policy["version"],
                "kit_version": self.kit_version,
                "participants": [{"participant_id": st.participant_id, "receipt_id": st.receipt_id, "readiness": st.readiness.value, "reasons": st.reasons} for st in statuses],
                "readiness": readiness.value,
                "rollback_criteria": rollback_criteria(self.kit_dir),
                "readiness_policy_sha256": digest(self.policy),
                "cab_quorum": 1 if demo else self.quorum,
                "created_by": actor.oid,
                "created_at": now.isoformat(),
            }
            if demo:
                # Frozen into the digest so the waiver is visible to every decision on this snapshot.
                payload["sod_waiver"] = Reason.SOD_WAIVED_DEMO.value
            snap = SnapshotRow(
                snapshot_id=new_id("snap"),
                wave_id=wave_id,
                version=version,
                digest=digest(payload),
                payload=payload,
                status="Open",
                created_by=actor.oid,
                expires_at=now + timedelta(hours=self.policy["snapshot_validity_hours"]),
            )
            s.add(snap)
            wave.current_snapshot_id = snap.snapshot_id
            wave.state_version += 1
            wave.status = "AwaitingDecision"
            wave.updated_at = now
        self._audit(actor, "snapshot.create", snap.snapshot_id, "ok")
        return snap

    def decide(self, actor: Principal, snapshot_id: str, version: int, snapshot_digest: str, outcome: str, reason: str) -> DecisionRow:
        def reject(r: Reason, detail: str = "") -> DecisionRejected:
            self._audit(actor, f"decision.{outcome.lower()}", snapshot_id, "rejected", r.value)
            return DecisionRejected(r, detail)

        if actor.is_agent:
            raise reject(Reason.AGENT_APPROVAL, "agent or application identities cannot record CAB decisions")
        if not actor.has_role("Federation.CAB"):
            raise reject(Reason.ROLE_DENIED, "CAB role required")
        if outcome not in ("Approve", "Reject", "Hold"):
            raise reject(Reason.ROLE_DENIED, "unknown outcome")
        if not reason.strip():
            raise reject(Reason.REVIEW_REQUIRED, "a reason is required")
        self.expire_snapshots()
        with self.db.session() as s:
            snap = s.get(SnapshotRow, snapshot_id)
            if snap is None:
                raise reject(Reason.SNAPSHOT_INVALIDATED, "unknown snapshot")
            wave = s.get(WaveRow, snap.wave_id)
            assert wave is not None
            if snap.created_by == actor.oid and get_settings().factory_demo_single_user:
                self._audit(actor, f"decision.{outcome.lower()}", snapshot_id, "waived", Reason.SOD_WAIVED_DEMO.value)
            elif snap.created_by == actor.oid:
                raise reject(Reason.SELF_APPROVAL, "the snapshot creator cannot decide on it")
            if snap.version != version or snap.digest != snapshot_digest or wave.current_snapshot_id != snapshot_id:
                raise reject(Reason.STALE_VERSION, "page shows an outdated snapshot")
            if snap.status_reason == "EXPIRED":
                raise reject(Reason.SNAPSHOT_EXPIRED)
            if snap.status not in ("Open", "Held"):
                raise reject(Reason.SNAPSHOT_INVALIDATED, f"snapshot is {snap.status}")
            if as_utc(snap.expires_at) <= utcnow():
                snap.status = "Invalidated"
                snap.status_reason = "EXPIRED"
                raise reject(Reason.SNAPSHOT_EXPIRED)
            if outcome == "Approve":
                readiness, statuses = self.wave_status()
                frozen = {p["participant_id"]: p["receipt_id"] for p in snap.payload["participants"]}
                current = {st.participant_id: st.receipt_id for st in statuses}
                if snap.payload["readiness"] != Readiness.READY.value or readiness != Readiness.READY:
                    raise reject(Reason.NOT_READY, "all participants must be Ready; Unknown is not Ready")
                if frozen != current:
                    raise reject(Reason.SNAPSHOT_INVALIDATED, "receipts changed since the snapshot was frozen")
                if (snap.payload.get("rollback_criteria") or {}).get("sha256") != rollback_criteria(self.kit_dir)["sha256"]:
                    raise reject(Reason.CRITERIA_MISMATCH, "the rollback criteria in force differ from the frozen ones; freeze a new snapshot")
                prior = s.scalar(
                    select(DecisionRow.decision_id)
                    .where(DecisionRow.snapshot_id == snapshot_id, DecisionRow.approver_id == actor.oid, DecisionRow.outcome == "Approve", DecisionRow.valid == true())
                    .limit(1)
                )
                if prior is not None:
                    raise reject(Reason.DUPLICATE_APPROVAL, "each CAB member counts once towards the quorum")
            if outcome == "Hold":
                # A hold is an objection: earlier approvals no longer count and members must re-confirm.
                for d in s.scalars(select(DecisionRow).where(DecisionRow.snapshot_id == snapshot_id, DecisionRow.outcome == "Approve", DecisionRow.valid == true())):
                    d.valid = False
                    d.invalidated_reason = "HELD"
            row = DecisionRow(decision_id=new_id("dec"), snapshot_id=snapshot_id, snapshot_version=version, approver_id=actor.oid, approver_name=actor.name, outcome=outcome, reason=reason[:2000])
            s.add(row)
            if outcome != "Approve":
                snap.status = {"Reject": "Rejected", "Hold": "Held"}[outcome]
                wave.status = {"Reject": "Rejected", "Hold": "OnHold"}[outcome]
            wave.state_version += 1
            wave.updated_at = utcnow()
        self._audit(actor, f"decision.{outcome.lower()}", snapshot_id, "ok")
        obs.event("federation.decision", snapshot_id=snapshot_id, outcome=outcome)
        if outcome == "Approve":
            self._apply_quorum(snapshot_id)
        return row

    def approvers(self, snapshot_id: str) -> list[str]:
        with self.db.session() as s:
            q = select(DecisionRow.approver_id).where(DecisionRow.snapshot_id == snapshot_id, DecisionRow.outcome == "Approve", DecisionRow.valid == true())
            return sorted(set(s.scalars(q)))

    def _apply_quorum(self, snapshot_id: str) -> None:
        """Runs after the approval commits, so concurrent approvals by different members still reach the quorum."""
        with self.db.session() as s:
            snap = s.get(SnapshotRow, snapshot_id)
            if snap is None or snap.status not in ("Open", "Held"):
                return
            n = len(set(s.scalars(select(DecisionRow.approver_id).where(DecisionRow.snapshot_id == snapshot_id, DecisionRow.outcome == "Approve", DecisionRow.valid == true()))))
            wave = s.get(WaveRow, snap.wave_id)
            if n < int(snap.payload.get("cab_quorum", self.quorum)) or wave is None or wave.current_snapshot_id != snapshot_id:
                return
            snap.status = "Approved"
            wave.status = "Approved"
            wave.state_version += 1
            wave.updated_at = utcnow()
            s.add(FedAudit(actor="system", actor_type="system", action="snapshot.quorum_reached", target=snapshot_id, outcome="ok", reason=f"{n}/{snap.payload.get('cab_quorum')}"))
        obs.event("federation.wave_approved", snapshot_id=snapshot_id, approvals=n)

    def _invalidate_snapshots(self, why: str, participant: str | None = None) -> None:
        with self.db.session() as s:
            for snap in s.scalars(select(SnapshotRow).where(SnapshotRow.status.in_(["Open", "Approved", "Held"]))):
                if participant and participant not in [p["participant_id"] for p in snap.payload["participants"]]:
                    continue
                snap.status = "Invalidated"
                snap.status_reason = "RECEIPT_CHANGED"
                for d in s.scalars(select(DecisionRow).where(DecisionRow.snapshot_id == snap.snapshot_id, DecisionRow.valid == true())):
                    d.valid = False
                    d.invalidated_reason = "RECEIPT_CHANGED"
                wave = s.get(WaveRow, snap.wave_id)
                if wave is not None and wave.current_snapshot_id == snap.snapshot_id:
                    wave.status = "Planning"
                    wave.state_version += 1
        obs.event("federation.snapshot_invalidated", why=why[:80])

    def expire_snapshots(self) -> int:
        return expire_snapshots(self.db, self.policy)

    def decisions(self, snapshot_id: str | None = None) -> list[DecisionRow]:
        self.expire_snapshots()
        with self.db.session() as s:
            q = select(DecisionRow).order_by(DecisionRow.created_at.desc())
            if snapshot_id:
                q = q.where(DecisionRow.snapshot_id == snapshot_id)
            rows = list(s.scalars(q.limit(50)))
            for r in rows:
                s.expunge(r)
            return rows

    def snapshots(self, wave_id: str = DEFAULT_WAVE) -> list[SnapshotRow]:
        self.expire_snapshots()
        with self.db.session() as s:
            rows = list(s.scalars(select(SnapshotRow).where(SnapshotRow.wave_id == wave_id).order_by(SnapshotRow.version.desc()).limit(20)))
            for r in rows:
                s.expunge(r)
            return rows

    def control_info(self) -> dict[str, Any]:
        """Non-business control data banks may poll: wave status and approved snapshot id only."""
        w = self.wave()
        return {"wave_id": w.wave_id, "status": w.status, "snapshot_id": w.current_snapshot_id, "state_version": w.state_version}

    def evidence_control(self, receipt_id: str, participant_id: str) -> ClosureControl:
        self.expire_snapshots()
        with self.db.session() as s:
            receipt = s.get(ReceiptRow, receipt_id)
            if receipt is None or receipt.participant_id != participant_id:
                obs.event("security.denied", action="closure.control", reason=Reason.SCOPE_DENIED.value)
                raise PermissionError(Reason.SCOPE_DENIED.value)
            result = ClosureControl(receipt_id=receipt_id, participant_id=participant_id, status="Incomplete")
            wave = s.get(WaveRow, DEFAULT_WAVE)
            snap = s.get(SnapshotRow, wave.current_snapshot_id) if wave is not None and wave.current_snapshot_id else None
            if receipt.revoked or snap is None or not any(p["receipt_id"] == receipt_id for p in snap.payload["participants"]):
                return result
            result.snapshot_id, result.snapshot_version = snap.snapshot_id, snap.version
            result.criteria_sha256 = (snap.payload.get("rollback_criteria") or {}).get("sha256")
            approvals = list(s.scalars(select(DecisionRow).where(DecisionRow.snapshot_id == snap.snapshot_id, DecisionRow.valid == true()).order_by(DecisionRow.decision_id)))
            result.decisions = [DecisionControl(decision_id=d.decision_id, outcome=d.outcome) for d in approvals]
            result.monitoring_observed = bool(
                s.scalar(
                    select(MetricWindowRow.event_id)
                    .where(MetricWindowRow.participant_id == participant_id, MetricWindowRow.processed == true(), MetricWindowRow.received_at >= snap.created_at)
                    .limit(1)
                )
            )
            alerts = list(s.scalars(select(AlertRow).where(AlertRow.target.in_([participant_id, DEFAULT_WAVE]), AlertRow.recorded_at >= snap.created_at)))
            result.unresolved_alerts = sum(a.status != "Decided" for a in alerts)
            decisions = list(s.scalars(select(MonitorDecisionRow).where(MonitorDecisionRow.alert_id.in_([a.alert_id for a in alerts])).order_by(MonitorDecisionRow.decision_id)))
            result.monitoring_decisions = [DecisionControl(decision_id=d.decision_id, outcome=d.option) for d in decisions]
            result.cab_quorum = int(snap.payload.get("cab_quorum", self.quorum))
            result.distinct_approvals = len({d.approver_id for d in approvals if d.outcome == "Approve"})
            quorum_met = result.distinct_approvals >= result.cab_quorum
            if snap.status == "Approved" and quorum_met and result.criteria_sha256 and result.monitoring_observed and result.unresolved_alerts == 0:
                result.status = "Complete"
            return result
