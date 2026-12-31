"""Evidence-gated readiness, snapshot-bound approval and agent charters: the decision side of the pattern.

These are pure, storage-free building blocks. Hosts persist the objects; the rules live here so that every domain gets
the same semantics:

- Readiness is Ready only when every required piece of evidence is present, fresh, intact, unrevoked and passed.
  Missing, stale or undetermined evidence is Unknown, never Ready; an empty participant set is Unknown.
- An approval binds to a frozen snapshot (version and digest). Agents, the snapshot's creator, stale pages, non-Ready
  snapshots and repeated votes are refused with a reason code; a quorum of distinct humans is required; a hold
  withdraws earlier approvals; any change to the evidence invalidates the snapshot.
- A charter registry refuses agents and tools that are not declared, and a lint flags charters that let an agent
  decide what the pattern reserves for the oracle or a human.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

READY, NOT_READY, UNKNOWN = "Ready", "NotReady", "Unknown"


# ---------------------------------------------------------------------- readiness


@dataclass(frozen=True)
class Requirement:
    requirement_id: str
    description: str = ""
    max_age: timedelta | None = None


@dataclass(frozen=True)
class Evidence:
    requirement_id: str
    outcome: str  # "passed" | "failed" | "undetermined"
    issued_at: datetime
    expires_at: datetime | None = None
    integrity_ok: bool = True
    revoked: bool = False
    reference: str = ""


@dataclass(frozen=True)
class Assessment:
    status: str
    reasons: tuple[str, ...]


def assess(requirements: Iterable[Requirement], evidence: Iterable[Evidence], now: datetime) -> Assessment:
    latest: dict[str, Evidence] = {}
    for e in evidence:
        if e.requirement_id not in latest or e.issued_at > latest[e.requirement_id].issued_at:
            latest[e.requirement_id] = e
    reasons: list[str] = []
    failed = unknown = False
    for req in requirements:
        e = latest.get(req.requirement_id)
        rid = req.requirement_id
        if e is None:
            reasons.append(f"{rid}:MISSING")
            unknown = True
            continue
        if not e.integrity_ok:
            reasons.append(f"{rid}:INTEGRITY")
            unknown = True
        if e.revoked:
            reasons.append(f"{rid}:REVOKED")
            unknown = True
        stale = e.issued_at > now or (e.expires_at is not None and e.expires_at <= now) or (req.max_age is not None and now - e.issued_at > req.max_age)
        if stale:
            reasons.append(f"{rid}:STALE")
            unknown = True
        if e.outcome == "failed":
            reasons.append(f"{rid}:FAILED")
            failed = True
        elif e.outcome != "passed":
            reasons.append(f"{rid}:UNDETERMINED")
            unknown = True
    status = NOT_READY if failed else UNKNOWN if unknown else READY
    return Assessment(status, tuple(reasons))


def combine(statuses: Iterable[str]) -> str:
    """Wave readiness: NotReady dominates, then Unknown; no participants at all is Unknown, never Ready."""
    seen = list(statuses)
    if not seen:
        return UNKNOWN
    if NOT_READY in seen:
        return NOT_READY
    if any(s != READY for s in seen):
        return UNKNOWN
    return READY


# ---------------------------------------------------------------------- snapshots and approvals


def digest(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str).encode()).hexdigest()


@dataclass
class Snapshot:
    snapshot_id: str
    version: int
    payload: dict[str, Any]
    created_by: str
    digest: str
    status: str = "Open"  # Open | Held | Approved | Rejected | Invalidated
    approvals: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class Actor:
    actor_id: str
    roles: frozenset[str]
    is_agent: bool = False


class Decision(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ApprovalBook:
    """In-memory reference semantics for snapshot-bound, quorum-based human approval."""

    def __init__(self, approver_role: str, creator_role: str, quorum: int = 2) -> None:
        if quorum < 1:
            raise ValueError("quorum must be at least 1")
        self.approver_role, self.creator_role, self.quorum = approver_role, creator_role, quorum
        self.snapshots: dict[str, Snapshot] = {}
        self.current: str | None = None
        self.log: list[dict[str, Any]] = []

    def freeze(self, actor: Actor, payload: dict[str, Any]) -> Snapshot:
        if actor.is_agent:
            raise self._refuse(actor, "freeze", "-", "HumanRequired")
        if self.creator_role not in actor.roles:
            raise self._refuse(actor, "freeze", "-", "RoleDenied")
        for s in self.snapshots.values():
            if s.status in ("Open", "Held", "Approved"):
                s.status = "Invalidated"
        version = len(self.snapshots) + 1
        snap = Snapshot(f"snap-{version}", version, dict(payload), actor.actor_id, digest(payload))
        self.snapshots[snap.snapshot_id] = snap
        self.current = snap.snapshot_id
        self.log.append({"actor": actor.actor_id, "action": "freeze", "target": snap.snapshot_id, "outcome": "ok"})
        return snap

    def invalidate(self, reason: str) -> None:
        """Evidence changed (new or revoked receipt, expiry): every open decision loses its subject."""
        for s in self.snapshots.values():
            if s.status in ("Open", "Held", "Approved"):
                s.status = "Invalidated"
                s.approvals.clear()
        self.log.append({"actor": "system", "action": "invalidate", "target": "*", "outcome": reason})

    def decide(self, actor: Actor, snapshot_id: str, version: int, presented_digest: str, outcome: str) -> Snapshot:
        snap = self.snapshots.get(snapshot_id)
        if actor.is_agent:
            raise self._refuse(actor, outcome, snapshot_id, "AgentApproval")
        if self.approver_role not in actor.roles:
            raise self._refuse(actor, outcome, snapshot_id, "RoleDenied")
        if snap is None or snap.status not in ("Open", "Held"):
            raise self._refuse(actor, outcome, snapshot_id, "SnapshotInvalidated")
        if snap.created_by == actor.actor_id:
            raise self._refuse(actor, outcome, snapshot_id, "SelfApproval")
        if snap.version != version or snap.digest != presented_digest or self.current != snapshot_id:
            raise self._refuse(actor, outcome, snapshot_id, "StaleVersion")
        if outcome == "Approve":
            if snap.payload.get("readiness") != READY:
                raise self._refuse(actor, outcome, snapshot_id, "NotReady")
            if actor.actor_id in snap.approvals:
                raise self._refuse(actor, outcome, snapshot_id, "DuplicateApproval")
            snap.approvals.add(actor.actor_id)
            if len(snap.approvals) >= self.quorum:
                snap.status = "Approved"
        elif outcome == "Hold":
            snap.approvals.clear()  # an objection: earlier approvals no longer count
            snap.status = "Held"
        elif outcome == "Reject":
            snap.status = "Rejected"
        else:
            raise self._refuse(actor, outcome, snapshot_id, "RoleDenied")
        self.log.append({"actor": actor.actor_id, "action": outcome, "target": snapshot_id, "outcome": "ok"})
        return snap

    def _refuse(self, actor: Actor, action: str, target: str, reason: str) -> Decision:
        self.log.append({"actor": actor.actor_id, "action": action, "target": target, "outcome": "rejected", "reason": reason})
        return Decision(reason)


# ---------------------------------------------------------------------- agent charters


class CharterViolation(PermissionError):
    pass


class CharterEntry(Protocol):
    @property
    def runtime_name(self) -> str: ...

    @property
    def tools(self) -> frozenset[str]: ...

    @property
    def hosts(self) -> frozenset[str]: ...


class CharterRegistry:
    """Refuses, before an agent is built, any agent that is not declared or any tool or host it was not granted."""

    def __init__(self, entries: Iterable[Any]) -> None:
        self.entries = tuple(entries)
        self.by_name = {e.runtime_name: e for e in self.entries}
        if len(self.by_name) != len(self.entries):
            raise ValueError("duplicate runtime names in charter")

    def charter_for(self, runtime_name: str, tool_names: set[str]) -> Any:
        entry = self.by_name.get(runtime_name)
        if entry is None:
            raise CharterViolation(f"no charter entry for agent {runtime_name!r}")
        extra = tool_names - entry.tools
        if extra:
            raise CharterViolation(f"{runtime_name} may not hold tools {sorted(extra)}")
        return entry

    def require_host(self, runtime_name: str, host: str) -> Any:
        entry = self.charter_for(runtime_name, set())
        if host not in entry.hosts:
            raise CharterViolation(f"{runtime_name} may not run on host {host!r}")
        return entry


RESERVED_VERBS = ("approve", "accept", "reject", "sign", "issue", "grant", "override", "cutover", "rollback", "deploy", "execute")


def lint_charter(entries: Iterable[Any], reserved_verbs: Iterable[str] = RESERVED_VERBS) -> list[str]:
    """Charter smells: a tool whose verb is a decision reserved for the oracle or a human (approve, sign, issue, ...)
    or that sets a verdict; recommending agents (L1/L2) holding tools; entries without an accountable owner or gate."""
    problems = []
    verbs = set(reserved_verbs)
    for e in entries:
        name = e.runtime_name
        for t in sorted(e.tools):
            if t.lower().split("_")[0] in verbs or "verdict" in t.lower():
                problems.append(f"{name}: tool {t!r} performs a decision reserved for the oracle or a human")
        if getattr(e, "autonomy", None) in ("L1", "L2") and e.tools:
            problems.append(f"{name}: autonomy {e.autonomy} must not hold action tools {sorted(e.tools)}")
        owner = str(getattr(e, "owner", "")).strip()
        if not owner or owner.lower() in (name.lower(), "agent"):
            problems.append(f"{name}: no accountable human owner")
        if not str(getattr(e, "human_gate", "")).strip():
            problems.append(f"{name}: no human gate")
    return problems
