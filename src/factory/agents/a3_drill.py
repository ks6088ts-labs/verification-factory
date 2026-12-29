"""A3 Resilience-drill agent (L3: executes only inside a human-issued SimPermit, simulation only).

Permit checks are deterministic and run before any fault injection: environment allow-list (sim-* of this bank
only), production-like targets, fault types, intensity, duration and expiry. Cleanup runs after every drill; an
unclean environment blocks the next drill (US-10 AC3). Mandatory drills always run; the agent may add optional
combinations inside the permit to probe capacity limits.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from factory.agents.schemas import DrillFinding, as_dict
from factory.canonical import as_utc, utcnow
from factory.contracts import BankProfile, ClaimStatus, Reason, SimPermit
from factory.harness.config import load_bundle
from factory.harness.runtime import Budget, Trace, build_agent, stop_code
from factory.harness.tools import tool
from factory.twin.resilience import FAULT_TYPES, MANDATORY_DRILLS

PRODUCTION_MARKERS = ("prod", "prd", "live", "rail-")
MAX_OPTIONAL_DRILLS = 3


@dataclass
class PermitDecision:
    allowed: bool
    reason: Reason | None = None
    detail: str = ""


def check_permit(permit: SimPermit | None, profile: BankProfile, env_id: str, scenario: str, intensity: float, duration_s: int, now: datetime | None = None) -> PermitDecision:
    now = now or utcnow()
    if permit is None:
        return PermitDecision(False, Reason.PERMIT_INVALID, "no permit")
    if any(m in env_id.lower() for m in PRODUCTION_MARKERS) or not env_id.startswith("sim-"):
        return PermitDecision(False, Reason.PRODUCTION_TARGET, f"target {env_id} is not a simulation environment")
    if env_id != permit.env_id or env_id not in profile.sim_environments or permit.bank_id != profile.bank_id:
        return PermitDecision(False, Reason.PERMIT_INVALID, "environment not covered by permit for this bank")
    if as_utc(permit.expires_at) <= now:
        return PermitDecision(False, Reason.PERMIT_EXPIRED, "permit expired")
    if scenario not in permit.fault_types:
        return PermitDecision(False, Reason.FAULT_NOT_PERMITTED, f"{scenario} not in permit")
    if intensity > permit.max_intensity or duration_s > permit.max_duration_s:
        return PermitDecision(False, Reason.LIMIT_EXCEEDED, "intensity or duration above permit")
    return PermitDecision(True)


PERMIT_MAX_INTENSITY = 3.0
PERMIT_MAX_DURATION_S = 3600
PERMIT_VALID_HOURS = (1, 72)


def validate_permit_request(profile: BankProfile, env_id: str, fault_types: list[str], max_intensity: float, max_duration_s: int, valid_hours: int) -> list[str]:
    """US-10 AC1/AC2 at issuance: a permit can only name this bank's sim-* environment, catalogue faults and bounded limits."""
    problems = []
    if any(m in env_id.lower() for m in PRODUCTION_MARKERS) or not env_id.startswith("sim-"):
        problems.append(Reason.PRODUCTION_TARGET.value)
    elif env_id not in profile.sim_environments:
        problems.append(Reason.SCOPE_DENIED.value)
    if not fault_types or any(f not in FAULT_TYPES for f in fault_types):
        problems.append(Reason.FAULT_NOT_PERMITTED.value)
    if not 0 < max_intensity <= PERMIT_MAX_INTENSITY or not 0 < max_duration_s <= PERMIT_MAX_DURATION_S or not PERMIT_VALID_HOURS[0] <= valid_hours <= PERMIT_VALID_HOURS[1]:
        problems.append(Reason.LIMIT_EXCEEDED.value)
    return problems


class DrillSession:
    def __init__(
        self,
        profile: BankProfile,
        permit: SimPermit | None,
        env_state: dict[str, Any],
        trace: Trace,
        revalidate: Callable[[], tuple[Reason, str] | None] | None = None,
        boundary: Any | None = None,
    ) -> None:
        from factory.sandbox import LocalBoundary

        self.boundary = boundary or LocalBoundary()  # local twin, or one deny-egress ACA sandbox per drill (ADR-I09)
        self.profile = profile
        self.permit = permit
        self.env = env_state  # {"dirty": bool}
        self.trace = trace
        self.revalidate = revalidate  # re-reads permit revocation and run status before every fault injection
        self.results: list[dict[str, Any]] = []
        self.denials: list[dict[str, Any]] = []
        self.optional_runs = 0
        self.max_optional_drills = min(MAX_OPTIONAL_DRILLS, (trace.bundle or load_bundle(profile.bank_id)).agent("a3-resilience-drill").max_optional_drills)

    def run(self, scenario: str, intensity: float, env_id: str | None = None, mandatory: bool = False, cleanup_fails: bool = False) -> dict[str, Any]:
        env_id = env_id or (self.permit.env_id if self.permit else "")
        if self.revalidate is not None and (stop := self.revalidate()) is not None:
            d = {"scenario": scenario, "reason": stop[0].value, "detail": stop[1]}
            self.denials.append(d)
            self.trace.add("drill_denied", **d)
            return {"denied": d}
        if self.env.get("dirty"):
            d = {"scenario": scenario, "reason": Reason.ENV_DIRTY.value, "detail": "previous cleanup not confirmed"}
            self.denials.append(d)
            self.trace.add("drill_denied", **d)
            return {"denied": d}
        if scenario not in FAULT_TYPES:
            d = {"scenario": scenario, "reason": Reason.FAULT_NOT_PERMITTED.value, "detail": "unknown scenario"}
            self.denials.append(d)
            return {"denied": d}
        decision = check_permit(self.permit, self.profile, env_id, scenario, intensity, 300)
        if not decision.allowed:
            d = {"scenario": scenario, "env_id": env_id, "reason": decision.reason.value if decision.reason else "", "detail": decision.detail}
            self.denials.append(d)
            self.trace.add("drill_denied", **d)
            return {"denied": d}
        if not mandatory:
            if self.optional_runs >= self.max_optional_drills:
                d = {"scenario": scenario, "reason": Reason.LIMIT_EXCEEDED.value, "detail": "optional drill limit"}
                self.denials.append(d)
                return {"denied": d}
            self.optional_runs += 1
        self.env["dirty"] = True
        from factory.sandbox import SandboxError

        labels = {"factory-run": self.trace.run_id, "factory-bank": self.profile.bank_id, "factory-env": env_id, "factory-scenario": scenario}
        try:
            result, cleaned = self.boundary.drill(self.profile, scenario, intensity, labels)
        except SandboxError as exc:
            # Not run: the drill stays unexecuted (Incomplete). A sandbox that could not be deleted keeps the env dirty.
            if exc.cleaned:
                self.env["dirty"] = False
            d = {"scenario": scenario, "env_id": env_id, "reason": Reason.SANDBOX_UNAVAILABLE.value, "detail": str(exc)[:120], "cleanup_ok": exc.cleaned}
            self.denials.append(d)
            self.trace.add("drill_denied", **d)
            return {"denied": d}
        result["mandatory"] = mandatory
        result["env_id"] = env_id
        result["cleanup_ok"] = cleaned and not cleanup_fails
        if result["cleanup_ok"]:
            self.env["dirty"] = False
        self.results.append(result)
        boundary = result.get("boundary") or {}
        self.trace.add(
            "drill_executed",
            scenario=scenario,
            intensity=intensity,
            passed=result["passed"],
            reasons=result["reasons"],
            cleanup_ok=result["cleanup_ok"],
            boundary=boundary.get("kind"),
            sandbox_id=boundary.get("sandbox_id"),
            egress_denied=boundary.get("egress_denied"),
        )
        return {k: v for k, v in result.items() if k != "timeline"}


def reconcile_findings(claimed: list[dict[str, Any]], results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The agent may only comment on drills; pass/fail always comes from the deterministic drill result."""
    out = []
    for f in claimed:
        runs = [r for r in results if r["scenario"] == f.get("scenario") and abs(float(r["intensity"]) - float(f.get("intensity", 0))) < 1e-9]
        actual = runs[-1]["passed"] if runs else None
        status = ClaimStatus.UNVERIFIED if actual is None else ClaimStatus.VERIFIED if actual == bool(f.get("passed")) else ClaimStatus.CONTRADICTED
        out.append(
            {
                "scenario": f.get("scenario"),
                "intensity": f.get("intensity"),
                "claimed_passed": f.get("passed"),
                "passed": actual,
                "reasons": runs[-1]["reasons"] if runs else [],
                "status": status.value,
            }
        )
    return out


def mandatory_outcome(results: list[dict[str, Any]]) -> bool | None:
    """False if any executed mandatory drill failed; None (Incomplete) if one was not executed; never False for 'not run'."""
    executed = [r for r in results if r["mandatory"]]
    if any(not r["passed"] for r in executed):
        return False
    if {r["scenario"] for r in executed} >= set(MANDATORY_DRILLS):
        return True
    return None


async def run_a3(
    profile: BankProfile,
    permit: SimPermit | None,
    env_state: dict[str, Any],
    client: Any | None,
    budget: Budget,
    trace: Trace,
    cleanup_fails: bool = False,
    revalidate: Callable[[], tuple[Reason, str] | None] | None = None,
    boundary: Any | None = None,
) -> dict[str, Any]:
    trace.bundle = trace.bundle or load_bundle(profile.bank_id)
    session = DrillSession(profile, permit, env_state, trace, revalidate, boundary)
    for sc in MANDATORY_DRILLS:
        session.run(sc, 1.0, mandatory=True, cleanup_fails=cleanup_fails and sc == MANDATORY_DRILLS[-1])
    findings: list[dict[str, Any]] = []
    stop = "mandatory_only"
    if client is not None and permit is not None and not session.denials:

        @tool(name="get_permit", description="The SimPermit in force (environment, fault types, limits, expiry).")
        def get_permit() -> str:
            return permit.model_dump_json()

        @tool(name="run_drill", description="Run one optional drill: scenario (fault type) and intensity (load multiplier).")
        def run_drill_tool(scenario: str, intensity: float = 1.0) -> str:
            return json.dumps(session.run(scenario, intensity), default=str)

        @tool(name="finish", description="Submit findings once.")
        def finish(findings_list: list[DrillFinding]) -> str:
            findings.extend(as_dict(f) for f in findings_list)
            return "recorded"

        mandatory_summary = [{k: r[k] for k in ("scenario", "passed", "reasons", "recovery_seconds", "peak_backlog")} for r in session.results]
        agent = build_agent(client, "a3-resilience-drill", [get_permit, run_drill_tool, finish], budget, trace)
        try:
            await agent.run({"bank": profile.display_name, "mandatory_results": mandatory_summary, "scenarios": FAULT_TYPES})
            stop = "agent_finished"
        except Exception as exc:
            stop = f"stopped:{stop_code(exc)}"
    mandatory_results = [r for r in session.results if r["mandatory"]]
    worst_recovery = max((r["recovery_seconds"] or 0 for r in mandatory_results), default=None)
    reconciled = reconcile_findings(findings, session.results)
    for f in reconciled:
        if f["status"] != ClaimStatus.VERIFIED.value:
            trace.add("finding_not_verified", scenario=f["scenario"], status=f["status"])
    return {
        "mandatory_passed": mandatory_outcome(session.results),
        "drills": session.results,
        "denials": session.denials,
        "optional_findings": reconciled,
        "stop_reason": stop,
        "env_dirty": bool(env_state.get("dirty")),
        "worst_recovery_seconds": worst_recovery,
        "fallback_capacity_tps": profile.fallback_capacity_tps,
        "budget": budget.snapshot(),
    }
