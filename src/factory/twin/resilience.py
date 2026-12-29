"""Deterministic resilience twin (US-10/US-11, NFR-07).

Discrete-time (100 ms) simulation of a bank's gateway pair, a shared component and a manual fallback path.
It records fault, failover, processing resume, consistency restoration and backlog clearance separately and
reconciles counts and amounts. A drill passes only if *all* criteria hold: resuming in time while leaving a
backlog or an inconsistency is a failure (US-11 AC3). Results are simulation outputs, not bank RTO/RPO.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any

DT = 0.1

FAULT_TYPES = {
    "single_node": "primary gateway node crash; failover to secondary",
    "dual_common_cause": "both gateway nodes lost through a shared component (HSM/MQ); manual fallback path",
    "capacity_after_recovery": "repair then 100 tps for 60 s on the recovered primary",
    "network_partition": "rail link partition; messages queue until the link heals",
    "surge_during_fallback": "common-cause loss while input surges to intensity x 100 tps",
}
MANDATORY_DRILLS = ["single_node", "dual_common_cause", "capacity_after_recovery"]


@dataclass
class DrillCriteria:
    max_resume_s: float = 60.0
    max_backlog_clear_after_input_end_s: float = 60.0
    load_tps: float = 100.0
    input_duration_s: float = 60.0


@dataclass
class DrillResult:
    scenario: str
    intensity: float
    passed: bool
    reasons: list[str]
    fault_at_s: float
    failover_at_s: float | None
    resume_at_s: float | None
    consistency_restored_at_s: float | None
    input_end_at_s: float
    backlog_cleared_at_s: float | None
    peak_backlog: int
    offered: int
    processed: int
    rejected: int
    pending: int
    duplicates: int
    offered_amount: str
    settled_amount: str
    recovery_seconds: float | None
    effective_capacity_tps: float
    mandatory: bool = True
    timeline: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def run_drill(
    scenario: str,
    *,
    failover_s: float,
    secondary_capacity_tps: float,
    fallback_capacity_tps: float,
    fallback_activation_s: float = 50.0,
    primary_capacity_tps: float = 200.0,
    intensity: float = 1.0,
    idempotent_replay: bool = True,
    criteria: DrillCriteria | None = None,
) -> DrillResult:
    if scenario not in FAULT_TYPES:
        raise ValueError(f"unknown scenario {scenario}")
    c = criteria or DrillCriteria()
    warmup = 10.0
    fault_at = warmup
    load = c.load_tps * (intensity if scenario == "surge_during_fallback" else 1.0)
    input_end = fault_at + c.input_duration_s
    amount_per_msg = Decimal(12345)

    if scenario == "single_node":
        outage, capacity = failover_s, secondary_capacity_tps
    elif scenario in ("dual_common_cause", "surge_during_fallback"):
        outage, capacity = fallback_activation_s, fallback_capacity_tps
    elif scenario == "network_partition":
        outage, capacity = 30.0 * intensity, primary_capacity_tps
    else:  # capacity_after_recovery
        outage, capacity = 5.0, primary_capacity_tps
    resume_target = fault_at + outage
    in_flight = int(load * 0.5)

    t = 0.0
    offered = processed = duplicates = 0
    backlog = 0.0
    carry = 0.0
    peak = 0
    resume_at: float | None = None
    cleared_at: float | None = None
    consistency_at: float | None = None
    reconcile_remaining = in_flight
    timeline: list[dict[str, Any]] = []
    horizon = input_end + 180.0
    while t < horizon:
        if t < input_end:
            arrivals = load * DT
            offered_step = int(arrivals + carry)
            carry = arrivals + carry - offered_step
            offered += offered_step
            backlog += offered_step
        up = t < fault_at or t >= resume_target
        if up:
            cap = (primary_capacity_tps if t < fault_at else capacity) * DT
            done = min(backlog, cap)
            backlog -= done
            processed += int(done)
            if t >= resume_target and resume_at is None:
                resume_at = round(t, 1)
            if t >= resume_target and reconcile_remaining > 0:
                reconcile_remaining -= int(capacity * DT)
                if reconcile_remaining <= 0 and consistency_at is None:
                    consistency_at = round(t, 1)
        peak = max(peak, int(backlog))
        if t >= input_end and backlog < 1 and cleared_at is None:
            cleared_at = round(t, 1)
            break
        if int(t * 10) % 50 == 0:
            timeline.append({"t": round(t, 1), "backlog": int(backlog), "up": up})
        t += DT

    if not idempotent_replay:
        duplicates = in_flight
    processed = offered - int(backlog) if cleared_at is None else offered
    pending = offered - processed
    settled = amount_per_msg * (processed + duplicates)
    reasons = []
    recovery = None if resume_at is None else round(resume_at - fault_at, 1)
    if recovery is None or recovery > c.max_resume_s:
        reasons.append("RESUME_TOO_SLOW")
    if cleared_at is None or cleared_at - input_end > c.max_backlog_clear_after_input_end_s:
        reasons.append("BACKLOG_NOT_CLEARED")
    if duplicates:
        reasons.append("DUPLICATES")
    if consistency_at is None:
        reasons.append("CONSISTENCY_NOT_RESTORED")
    if pending or settled != amount_per_msg * offered:
        reasons.append("RECONCILIATION_MISMATCH")
    return DrillResult(
        scenario=scenario,
        intensity=intensity,
        passed=not reasons,
        reasons=reasons,
        fault_at_s=fault_at,
        failover_at_s=resume_target if scenario == "single_node" else None,
        resume_at_s=resume_at,
        consistency_restored_at_s=consistency_at,
        input_end_at_s=input_end,
        backlog_cleared_at_s=cleared_at,
        peak_backlog=peak,
        offered=offered,
        processed=processed,
        rejected=0,
        pending=pending,
        duplicates=duplicates,
        offered_amount=str(amount_per_msg * offered),
        settled_amount=str(settled),
        recovery_seconds=recovery,
        effective_capacity_tps=capacity,
        mandatory=scenario in MANDATORY_DRILLS,
        timeline=timeline,
    )
