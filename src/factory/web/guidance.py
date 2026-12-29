"""What a person should do next, in plain English, derived from existing state.

Presentation only: nothing here grants or refuses anything. Every rule is enforced by the services, and these functions
read the same state so that the page does not offer a step the service would refuse. Codes without a text are shown as
they are, never guessed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from factory.auth import Principal
from factory.canonical import as_utc
from factory.db import EvidencePackageRow, ReceiptIssued, Run, SimPermitRow, SnapshotRow, WaveRow

Tone = Literal["action", "progress", "done", "blocked"]

ROLE_LABELS = {
    "Operator": "Bank operator",
    "LegacyExpert": "Legacy expert",
    "ResilienceLead": "Resilience lead",
    "Auditor": "Bank auditor",
    "Reader": "Reader",
    "PMO": "Federation PMO",
    "CAB": "Change board (CAB)",
}

STEP_LABELS = {
    "preflight": "Check setup",
    "a1_understanding": "Describe old gateway",
    "a2_mandatory": "Mandatory tests",
    "a2_adaptive": "Extra probes",
    "a3_drill": "Failure drills",
    "a5_evidence": "Build evidence",
    "finalize": "Final verdict",
}

# Symbols in templates/_icons.html.
STEP_ICONS = {
    "preflight": "gear",
    "a1_understanding": "file",
    "catalog_review": "user",
    "a2_mandatory": "list",
    "a2_adaptive": "search",
    "a3_drill": "bolt",
    "a5_evidence": "shield",
    "finalize": "flag",
}

RUN_TYPE_LABELS = {"bank-regression": "Full regression", "understanding-only": "Understanding only", "drill-only": "Drill only"}

REASONS = {
    # run and permit
    "CatalogReviewRequired": "A legacy expert must confirm the description of the old gateway before testing starts.",
    "PermitRequired": "The failure drills need a valid SimPermit from the resilience lead.",
    "BlockedConfiguration": "The configuration does not allow this run. No test was executed.",
    "KitRejected": "The shared test kit failed its signature check, so it was not used.",
    "PermitInvalid": "The SimPermit does not exist or was revoked.",
    "PermitExpired": "The SimPermit has expired. The resilience lead can issue a new one.",
    "PermitRevoked": "The SimPermit was revoked, so the remaining drills were stopped.",
    "PermitSelfIssued": "The person who issues a SimPermit cannot use it for their own run. Someone else must issue it.",
    "RunNotActive": "The run is no longer active.",
    "ProductionTarget": "Only simulation environments are allowed. Production systems are never a valid target.",
    "FaultNotPermitted": "This type of failure is not covered by the SimPermit.",
    "LimitExceeded": "The requested value is above the allowed limit.",
    "EnvironmentNotCleaned": "The simulation environment was not cleaned after the last drill. The resilience lead must confirm the cleanup.",
    "BudgetExhausted": "The AI agent used up its budget before it finished.",
    "ToolDenied": "The AI agent asked for a tool it is not allowed to use.",
    "LlmUnavailable": "The AI model did not answer.",
    "ContentFiltered": "The AI model's content filter stopped the answer.",
    "HostedAgentFailed": "The hosted AI agent did not return a usable result.",
    "SandboxUnavailable": "The isolated drill environment was not available.",
    "RetryLimitExceeded": "The run was retried too many times and was stopped.",
    "LeaseHeld": "Another worker is still processing this run.",
    "IdempotencyConflict": "This request was already sent with different content. Reload the page and try again.",
    "SchemaUnavailable": "The official message schema is missing, so the format could not be checked.",
    # people and permissions
    "ScopeDenied": "This portal cannot access another bank's data.",
    "RoleDenied": "Your role does not allow this action.",
    "SelfApproval": "You cannot approve your own work. Someone else must do this.",
    "AgentApproval": "Only people can decide. Agents and applications are refused.",
    "HumanRequired": "Only a person can do this. Agents and applications are refused.",
    "DuplicateApproval": "You already approved. A different board member must give the next approval.",
    "SoDWaivedDemo": "Separation of duties was waived for a single-user demo. This is not a valid approval process.",
    "ReviewRequired": "A written reason is required.",
    # evidence and receipts
    "SignatureInvalid": "The signature is not valid.",
    "UntrustedIssuer": "The signature comes from an unknown signer.",
    "DigestMismatch": "A file changed after it was signed or reviewed.",
    "MissingArtifact": "A required file is missing.",
    "ExportDenied": "The export gate blocked data that must not leave the bank.",
    "Suppressed": "The number is too small to share without revealing details.",
    "EVIDENCE_INVALID": "The evidence failed its integrity check.",
    "EVIDENCE_INCOMPLETE": "The run did not finish with a full result.",
    "PROFILE_CHANGED": "The bank's configuration changed after the run. A new run is needed.",
    "REVOCATION_PENDING": "An earlier receipt is still being withdrawn. New results wait until that is done.",
    # readiness
    "RECEIPT_MISSING": "The bank has not shared a result yet.",
    "RECEIPT_EXPIRED": "The shared result is too old.",
    "RECEIPT_REVOKED": "The bank withdrew its shared result.",
    "RECEIPT_CHANGED": "A bank shared or withdrew a result after this snapshot was frozen.",
    "RECEIPT_UNKNOWN": "The shared result does not say whether the bank is ready.",
    "RECEIPT_NOT_READY": "The bank reported that it is not ready.",
    "KIT_VERSION_MISMATCH": "The bank tested with a different version of the shared test kit.",
    "SIGNATURE_INVALID": "The signature of the shared result is not valid.",
    "MANDATORY_FAILED": "Mandatory tests failed.",
    "MANDATORY_UNDETERMINED": "Some mandatory tests have no result.",
    "MANDATORY_COUNTS_INVALID": "The shared test counts do not add up.",
    "DRILL_FAILED": "A mandatory failure drill failed.",
    "DRILL_MISSING": "The mandatory failure drills have not been run.",
    "REVIEW_PENDING": "The bank's auditor has not reviewed the evidence yet.",
    "REVIEW_REJECTED": "The bank's auditor rejected the evidence.",
    # snapshots and monitoring
    "StaleVersion": "Something changed since you opened this page. Reload it and try again.",
    "SnapshotExpired": "This snapshot has expired. The PMO can freeze a new one.",
    "SnapshotInvalidated": "This snapshot is no longer valid. The PMO can freeze a new one.",
    "NotReady": "Every bank must be ready before the board can approve.",
    "CriteriaMismatch": "The rollback criteria changed after the snapshot was frozen. The PMO must freeze a new one.",
    "EXPIRED": "The snapshot passed its expiry time.",
    "SUPERSEDED": "A newer snapshot replaced this one.",
    "HELD": "A board member recorded a hold, so earlier approvals no longer count.",
    "StaleData": "The data is too old to rely on.",
    "InsufficientData": "There is not enough data for a result.",
    "CONTROL_UNAVAILABLE": "The federation did not answer.",
}

MONITOR_RULES = {
    "MON-REJ-01": "Too many payments were rejected",
    "MON-INT-01": "Payments were lost, duplicated or altered",
    "MON-FRESH-01": "A bank stopped sending data",
    "MON-DATA-01": "The data is not enough to judge",
    "MON-CRIT-01": "The rollback criteria in force are not the approved ones",
}

FAULT_LABELS = {
    "single_node": "One gateway node fails",
    "dual_common_cause": "Both nodes fail together",
    "capacity_after_recovery": "Backlog after recovery",
    "network_partition": "Network link is cut",
    "surge_during_fallback": "Traffic surge during fallback",
}


def explain(code: Any) -> str:
    """Plain-English text for a code, or an empty string when there is none."""
    return REASONS.get(str(code), "")


def explained_codes(detail: Any) -> list[tuple[str, str]]:
    """Every known code mentioned in an error detail, with its text."""
    return [(token, REASONS[token]) for token in dict.fromkeys(re.findall(r"[A-Za-z_]+", str(detail))) if token in REASONS]


def required_role(detail: Any) -> str:
    """The role named by an authorization refusal, in plain English."""
    match = re.fullmatch(r"role (\S+) required", str(detail))
    return role_label(match.group(1)) if match else ""


def chart_segments(passed: int, failed: int, total: int) -> list[tuple[str, float, float]]:
    """(tone, start, length) in percent for a chart of test results, or nothing when the counts do not add up.

    Whatever is neither passed nor failed is drawn as unknown. A failure or an unknown is never too thin to see.
    """
    if total <= 0 or min(passed, failed) < 0 or passed + failed > total:
        return []
    minimum = total * 0.015
    weights = {"ok": float(passed), "bad": max(failed, minimum) if failed else 0.0, "unk": max(total - passed - failed, minimum) if passed + failed < total else 0.0}
    segments: list[tuple[str, float, float]] = []
    start = 0.0
    for name, weight in weights.items():
        if weight:
            length = 100 * weight / sum(weights.values())
            segments.append((name, round(start, 2), round(length, 2)))
            start += length
    return segments


def shared_counts(text: str) -> tuple[int, int, int] | None:
    """(passed, failed, total) from the federation's summary of a receipt, or None when it has no consistent counts."""
    match = re.fullmatch(r"(\d+)/(\d+) passed, (\d+) failed, (\d+) undetermined", text)
    if match is None:
        return None
    passed, total, failed, undetermined = map(int, match.groups())
    return (passed, failed, total) if total and passed + failed + undetermined == total else None


def role_label(role: str) -> str:
    return ROLE_LABELS.get(role.rsplit(".", 1)[-1], role)


@dataclass(frozen=True)
class NextStep:
    tone: Tone
    title: str
    detail: str = ""
    role: str | None = None  # full app role of the person who acts next
    can_act: bool = False
    action: str = ""  # which form or link the page shows when can_act is true
    not_by: frozenset[str] = frozenset()  # people who may not act, even with the role

    @property
    def actor(self) -> str:
        return role_label(self.role) if self.role else ""


def _act(p: Principal, role: str, action: str, title: str, detail: str, *, not_by: Iterable[str] = (), demo: bool = False) -> NextStep:
    excluded = frozenset() if demo else frozenset(not_by)
    return NextStep("action", title, detail, role, p.has_role(role) and not p.is_agent and p.oid not in excluded, action, excluded)


def usable_permits(permits: Iterable[SimPermitRow], now: datetime, *, not_issued_by: Iterable[str], demo: bool = False) -> list[SimPermitRow]:
    """Permits a run could use now: not revoked, not expired and not issued by the people using them."""
    excluded = set() if demo else set(not_issued_by)
    return [x for x in permits if not x.revoked and as_utc(x.expires_at) > now and x.approved_by not in excluded]


def run_next_step(bank_id: str, run: Run, p: Principal, *, permits: Sequence[SimPermitRow], current_step: str | None, package: NextStep | None, demo: bool = False) -> NextStep:
    role = f"Bank.{bank_id}."
    if run.status == "Queued":
        return NextStep("progress", "Waiting for a worker", "The run starts automatically.")
    if run.status == "Running":
        return NextStep("progress", f"Working on: {STEP_LABELS.get(current_step or '', current_step or 'finishing')}", "This page updates by itself.")
    if run.status == "WaitingForHuman":
        if run.reason == "CatalogReviewRequired" and not run.baseline_review_id:
            detail = "Read the draft description of the old gateway below, then approve it or return it. Testing starts only after an approval."
            return _act(p, role + "LegacyExpert", "catalog-review", "Confirm how the old gateway behaves", detail, not_by=[run.requested_by], demo=demo)
        if not permits:
            detail = "The failure drills need a valid SimPermit, and none can be used for this run. Issue one, then the operator resumes the run."
            return _act(p, role + "ResilienceLead", "issue-permit", "Issue a SimPermit", detail, not_by=[run.requested_by], demo=demo)
        detail = "The specification is approved." if run.baseline_review_id else explain(run.reason) or run.reason_detail or ""
        return _act(p, role + "Operator", "resume", "Resume the run", f"{detail} Choose the SimPermit for the failure drills, then continue.".strip())
    if run.status == "Completed":
        if run.run_type != "bank-regression":
            return NextStep("done", "This partial run is finished", "It does not count as readiness evidence. Start a full regression for that.")
        if package is not None:
            return package
        return NextStep("blocked", "No evidence package was created", "Start a new run.")
    why = explain(run.reason) or run.reason_detail or ""
    return NextStep("blocked", f"The run ended as {run.status}", f"{why} It gives no readiness evidence. Start a new run when the cause is fixed.".strip())


def package_next_step(
    bank_id: str,
    pkg: EvidencePackageRow,
    run: Run,
    p: Principal,
    *,
    receipts: Sequence[ReceiptIssued],
    reviewed_at: datetime | None = None,
    integrity_ok: bool = True,
    demo: bool = False,
) -> NextStep:
    """``receipts`` are the receipts of this package; ``reviewed_at`` is the time of its latest review."""
    role = f"Bank.{bank_id}."
    if pkg.review_status == "Superseded":
        return NextStep("done", "A newer version replaced this package", "Open the newest package for this run.")
    if not integrity_ok:
        return NextStep("blocked", "Do not use this evidence", "It failed the integrity check, so it cannot be accepted or shared. Find out what changed, then start a new run.")
    if pkg.review_status == "Pending":
        detail = "Check that the evidence describes the result correctly. Accepting a report about a failed test does not turn it into a pass."
        return _act(p, role + "Auditor", "review", "Review the evidence", detail, not_by=[run.requested_by], demo=demo)
    if pkg.kind != "readiness":
        return NextStep("done", f"Closure evidence {pkg.review_status.lower()}", "Closure evidence is not shared as a readiness result.")
    current = [r for r in receipts if r.status == "Issued" and r.send_status == "Sent" and (reviewed_at is None or as_utc(r.issued_at) >= as_utc(reviewed_at))]
    if current:
        readiness = str(current[0].payload.get("readiness", "Unknown"))
        if readiness == "Ready":
            return NextStep("done", "Shared with the federation as ready", "Nothing more to do in this bank for this run.")
        reasons = " ".join(explain(c) or str(c) for c in current[0].payload.get("reason_codes", []))
        return NextStep("done", f"Shared with the federation as {'not ready' if readiness == 'NotReady' else 'unknown'}", f"{reasons} Fix the cause, then start a new run.".strip())
    if any(r.status == "Superseded" for r in receipts):
        return NextStep("done", "A newer result was shared", "The federation now uses the result of another package.")
    detail = "Only a signed summary with counts and status codes leaves the bank. The evidence is checked again before it is sent."
    return _act(p, role + "Operator", "share", "Share the result with the federation", detail)


def wave_next_step(readiness: str, wave: WaveRow, snap: SnapshotRow | None, p: Principal, *, approvers: Sequence[str] = (), open_alerts: int = 0, demo: bool = False) -> NextStep:
    cab, pmo = "Federation.CAB", "Federation.PMO"
    if wave.status == "Suspended":
        if open_alerts:
            return _act(p, cab, "monitor", "Decide on the open alerts", "The wave is suspended because monitoring found a problem. Open Monitoring and record a decision.")
        detail = "Every alert has a decision, but the wave stays suspended. To continue, freeze a new snapshot and let the board approve it again."
        return _act(p, pmo, "freeze", "Freeze a new snapshot to continue", detail)
    if wave.status in ("Approved", "InCutover"):
        return NextStep("progress", "The simulated cutover is running", "Open Monitoring to follow it.", action="monitor")
    if snap is not None and snap.status in ("Open", "Held") and snap.payload.get("readiness") == "Ready" and readiness == "Ready":
        quorum = int(snap.payload.get("cab_quorum", 2))
        title = f"Board decision needed: {len(approvers)} of {quorum} approvals"
        return _act(p, cab, "decide", title, "Different board members must approve this exact snapshot.", not_by=[snap.created_by, *approvers], demo=demo)
    if readiness == "Ready":
        return _act(p, pmo, "freeze", "Freeze a snapshot for the board", "Every bank is ready. A snapshot fixes this state, so that the board decides on evidence that cannot change.")
    if snap is not None and snap.status == "Open":
        return _act(p, cab, "decide", "Record a hold or a rejection", "Not every bank is ready, so approval is not possible.", not_by=[snap.created_by], demo=demo)
    return NextStep("blocked", "Waiting for the banks", "The wave cannot be approved yet. Each bank below shows what is missing.")


def run_progress(run: Run, steps: dict[str, Any], order: Sequence[str]) -> list[dict[str, str]]:
    """Stepper items. A committed step without a verdict is "done", never shown as passed."""
    items: list[dict[str, str]] = []
    reached = False

    def add(name: str, label: str, done: bool, qualification: str = "") -> None:
        nonlocal reached
        if done:
            note = qualification if qualification in ("Passed", "Failed", "Incomplete") else "Done"
            items.append({"name": name, "label": label, "state": "bad" if qualification == "Failed" else "done", "note": note})
            return
        state, note = "", "Not started"
        if not reached:
            reached = True
            state, note = {"Queued": ("now", "Waiting to start"), "Running": ("now", "In progress"), "WaitingForHuman": ("now", "Waiting for a person")}.get(run.status, ("stopped", "Stopped here"))
        items.append({"name": name, "label": label, "state": state, "note": note})

    for name in order:
        if name == "a2_mandatory":
            add("catalog_review", "Expert review", bool(run.baseline_review_id))
        step = steps.get(name)
        add(name, STEP_LABELS.get(name, name), step is not None and step.committed_at is not None, step.qualification if step is not None else "")
    return items
