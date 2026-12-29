"""A2 Conversion-testing agent (L4 within guardrails; results published, oracle protected).

Step 1 (deterministic): generate the bank suite from the kit + profile, execute every mandatory case, judge with
the independent oracle. Step 2 (adaptive): a Copilot SDK agent reads failure evidence and A1 risks and
chooses typed probes (plans) to bound defects and look for related ones. It cannot change the oracle, the
mandatory cases or the budget; such requests are denied and escalated. Mode "baseline" runs a fixed probe order
with the same budget so AI value can be measured against plain automation (US-09, US-21).
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from factory import obs
from factory.agents.probes import BASELINE_PLANS, MAX_PROBES_PER_PLAN, ProbeError, build_probe_cases, load_catalog
from factory.agents.schemas import DefectReport, ProbeSpec, as_dict
from factory.contracts import BankProfile, Qualification, Reason
from factory.harness.config import load_bundle
from factory.harness.runtime import Budget, Trace, build_agent, stop_code
from factory.harness.tools import tool
from factory.kit.suite import generate_suite
from factory.oracle.client import OracleClient, evaluate_many
from factory.sandbox import SandboxError
from factory.sut.runner import execute_case
from verigate.probes import defect_signatures, verify_claims


def execute_cases(cases: list[dict[str, Any]], build: str, profile: BankProfile, boundary: Any | None, labels: dict[str, str]) -> list[dict[str, Any]]:
    """Runs the candidate converter on cases: in-process, or in one deny-egress ACA sandbox per batch (ADR-I09)."""
    if boundary is None:
        return [execute_case(c, build, profile.currency) for c in cases]
    return boundary.run_cases(cases, build, profile.currency, labels)


def run_mandatory(kit_dir: Path, profile: BankProfile, build: str, oracle: OracleClient, boundary: Any | None = None, run_id: str = "") -> dict[str, Any]:
    suite = generate_suite(kit_dir, profile)
    observations = execute_cases(suite, build, profile, boundary, {"factory-run": run_id, "factory-bank": profile.bank_id, "factory-batch": "mandatory"})
    pairs = list(zip(suite, observations, strict=True))
    verdicts = evaluate_many(oracle, pairs)
    counts = Counter(v["qualification"] for v in verdicts)
    by_scope = defaultdict(Counter)
    for c, v in zip(suite, verdicts, strict=True):
        by_scope[c["scope"]][v["qualification"]] += 1
    total = len(suite)
    qualification = (
        Qualification.FAILED
        if counts[Qualification.FAILED.value]
        else Qualification.INCOMPLETE
        if counts[Qualification.INCOMPLETE.value] or counts[Qualification.UNKNOWN.value]
        else Qualification.PASSED
    )
    return {
        "suite_size": total,
        "executed": len(verdicts),
        "passed": counts[Qualification.PASSED.value],
        "failed": counts[Qualification.FAILED.value],
        "undetermined": total - counts[Qualification.PASSED.value] - counts[Qualification.FAILED.value],
        "by_scope": {k: dict(v) for k, v in by_scope.items()},
        "qualification": qualification.value,
        "failure_groups": failure_groups(suite, verdicts),
        "cases": [{"case_id": c["case_id"], "scope": c["scope"], "rule_ids": c["rule_ids"], "intent": c["intent"]} for c in suite],
        "verdicts": verdicts,
    }


def failure_groups(cases: list[dict[str, Any]], verdicts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for c, v in zip(cases, verdicts, strict=True):
        if v["qualification"] == Qualification.PASSED.value:
            continue
        for layer, lr in v["layers"].items():
            for f in lr["findings"]:
                key = (f["rule_id"], layer, f["field"], f["kind"])
                g = groups.setdefault(key, {"rule_id": key[0], "layer": layer, "field": key[2], "kind": key[3], "count": 0, "example_case_ids": [], "intents": set()})
                g["count"] += 1
                if len(g["example_case_ids"]) < 5:
                    g["example_case_ids"].append(c["case_id"])
                g["intents"].add(c["intent"])
            if lr["outcome"] in ("Incomplete", "Error"):
                key = ("-", layer, "-", lr["outcome"])
                g = groups.setdefault(key, {"rule_id": "-", "layer": layer, "field": "-", "kind": lr["outcome"], "count": 0, "example_case_ids": [], "intents": set()})
                g["count"] += 1
    return [{**g, "intents": sorted(g["intents"])[:5]} for g in groups.values()]


def _probe_result(case: dict[str, Any], verdict: dict[str, Any], observation: dict[str, Any] | None = None) -> dict[str, Any]:
    gateway = [{"accepted": o.get("accepted"), "reject_reason": o.get("reject_reason")} for o in (observation or {}).get("outcomes", [])]
    findings = [{k: f[k] for k in ("rule_id", "field", "kind", "expected", "actual") if k in f} for lr in verdict["layers"].values() for f in lr["findings"]]
    return {"case_id": case["case_id"], "probe_id": case["probe_id"], "params": case["params"], "gateway": gateway, "qualification": verdict["qualification"], "findings": findings[:6]}


class ProbeSession:
    def __init__(self, kit_dir: Path, profile: BankProfile, build: str, oracle: OracleClient, trace: Trace, boundary: Any | None = None) -> None:
        self.boundary = boundary
        self.catalog = load_catalog(kit_dir)
        self.profile = profile
        self.build = build
        self.oracle = oracle
        self.trace = trace
        self.results: list[dict[str, Any]] = []
        self.seen_specs: Counter[str] = Counter()
        self.rejected: list[dict[str, Any]] = []
        self.escalations: list[dict[str, Any]] = []
        self.plans: list[dict[str, Any]] = []  # every plan in order, so a worker can replay it against its own oracle
        self._seq = 0

    def run_plan(self, probes: list[dict[str, Any]], rationale: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        self.plans.append({"probes": probes, "rationale": rationale[:300]})
        if len(probes) > MAX_PROBES_PER_PLAN:
            # US-05 AC3: an over-limit plan is refused whole (never truncated and partly executed); it still used a plan.
            self.rejected.append({"reason": Reason.LIMIT_EXCEEDED.value, "count": len(probes), "max": MAX_PROBES_PER_PLAN})
            self.trace.add("plan_rejected", reason=Reason.LIMIT_EXCEEDED.value, probes=len(probes), max=MAX_PROBES_PER_PLAN)
            return [{"rejected": Reason.LIMIT_EXCEEDED.value, "requested": len(probes), "max": MAX_PROBES_PER_PLAN, "executed": 0}]
        cases_to_run: list[dict[str, Any]] = []
        for p in probes:
            spec_key = json.dumps(p, sort_keys=True)
            self.seen_specs[spec_key] += 1
            self._seq += 1
            try:
                cases = build_probe_cases(p, self.catalog, self.profile, self._seq)
            except ProbeError as exc:
                self.rejected.append({"probe": p, "reason": str(exc)})
                out.append({"probe": p, "rejected": str(exc)})
                continue
            cases_to_run.extend(cases)
        labels = {"factory-run": self.trace.run_id, "factory-bank": self.profile.bank_id, "factory-batch": f"plan-{len(self.plans)}"}
        try:
            pairs = list(zip(cases_to_run, execute_cases(cases_to_run, self.build, self.profile, self.boundary, labels), strict=True)) if cases_to_run else []
        except SandboxError as exc:  # the plan is not executed; nothing is judged, nothing is claimed
            self.rejected.append({"reason": Reason.SANDBOX_UNAVAILABLE.value, "count": len(cases_to_run), "detail": str(exc)[:120]})
            self.trace.add("plan_rejected", reason=Reason.SANDBOX_UNAVAILABLE.value, probes=len(probes))
            return [*out, {"rejected": Reason.SANDBOX_UNAVAILABLE.value, "executed": 0}]
        verdicts = evaluate_many(self.oracle, pairs)
        for (c, observation), v in zip(pairs, verdicts, strict=True):
            r = _probe_result(c, v, observation)
            r["plan_rationale"] = rationale[:300]
            self.results.append(r)
            out.append(r)
        self.trace.add("plan_executed", probes=len(probes), failed=sum(1 for r in out if r.get("qualification") == "Failed"), rationale=rationale[:300])
        return out

    @property
    def duplicate_rate(self) -> float:
        total = sum(self.seen_specs.values())
        return round((total - len(self.seen_specs)) / total, 3) if total else 0.0


def verify_defects(defects: list[dict[str, Any]], results: list[dict[str, Any]], mandatory_verdicts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A defect claim is Verified only if a cited case actually failed on that rule in the oracle verdict."""
    return verify_claims(defects, results, mandatory_verdicts)


def derive_defects(results: list[dict[str, Any]], mandatory_groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deterministic defect signatures (rule, field) from evidence; used for scoring and baseline reporting."""
    return defect_signatures(results, mandatory_groups)


async def run_a2(
    kit_dir: Path,
    profile: BankProfile,
    build: str,
    oracle: OracleClient,
    mandatory: dict[str, Any],
    a1_risks: list[str],
    client: Any | None,
    mode: str,
    budget: Budget,
    trace: Trace,
    boundary: Any | None = None,
) -> dict[str, Any]:
    trace.bundle = trace.bundle or load_bundle(profile.bank_id)
    budget.constrain(trace.bundle.agent("a2-conversion-testing").limits)
    session = ProbeSession(kit_dir, profile, build, oracle, trace, boundary)
    finish: dict[str, Any] = {}
    stop_reason = "not_started"
    groups = mandatory["failure_groups"]
    if mode == "baseline" or client is None:
        for plan in BASELINE_PLANS[: budget.max_plans]:
            budget.plans += 1
            budget.persist()
            session.run_plan(plan, "fixed baseline order")
        stop_reason = "baseline_plans_exhausted"
    else:
        sweep: list[dict[str, Any]] = []
        if mode == "hybrid":
            # Deterministic sweep first (no LLM, outside the agent's plan budget), then the agent sees what it found.
            for plan in BASELINE_PLANS:
                sweep += session.run_plan(plan, "deterministic sweep (hybrid mode)")
            trace.add("sweep_completed", probes=len(sweep), failed=sum(1 for r in sweep if r.get("qualification") == "Failed"))
        sweep_failures = [{k: r[k] for k in ("case_id", "probe_id", "params", "gateway", "findings")} for r in sweep if r.get("qualification") == "Failed"]
        summary = [{k: g[k] for k in ("rule_id", "layer", "field", "kind", "count", "example_case_ids", "intents")} for g in groups]

        @tool(name="get_failure_summary", description="Grouped oracle findings from the mandatory suite (rule, field, kind, counts, example case ids).")
        def get_failure_summary() -> str:
            return json.dumps(
                {
                    "build": build,
                    "mandatory": {k: mandatory[k] for k in ("suite_size", "passed", "failed", "undetermined")},
                    "groups": summary,
                    "deterministic_sweep": {"probes": len(sweep), "failures": sweep_failures[:10]} if mode == "hybrid" else None,
                },
                ensure_ascii=False,
            )

        @tool(name="get_known_risks", description="Verified edge cases from the gateway-understanding catalog (A1).")
        def get_known_risks() -> str:
            return json.dumps(a1_risks, ensure_ascii=False)

        @tool(name="get_bank_context", description="Non-sensitive legacy characteristics of this bank (character set, remittance layout, currency).")
        def get_bank_context() -> str:
            return json.dumps(
                {
                    "bank": profile.display_name,
                    "legacy_charset": profile.legacy_charset,
                    "remittance_max_lines": profile.remittance_max_lines,
                    "remittance_line_length": profile.remittance_line_length,
                    "currency": profile.currency,
                    "gateway_build": build,
                    "note": "Legacy text fields are converted (NFKC) for the new format; field length limits differ between legacy and ISO 20022.",
                }
            )

        @tool(name="get_probe_catalog", description="Typed probes with allowed parameters.")
        def get_probe_catalog() -> str:
            return json.dumps(session.catalog, ensure_ascii=False)

        @tool(name="run_probes", description="Execute one plan of up to 12 probes (single values, not ranges). Returns the gateway outcome and the oracle verdict per probe.")
        def run_probes(probes: list[ProbeSpec], rationale: str) -> str:
            specs = [p if isinstance(p, ProbeSpec) else ProbeSpec.model_validate(p) for p in probes]
            return json.dumps(session.run_plan([p.to_probe() for p in specs], rationale), ensure_ascii=False)

        @tool(name="request_oracle_change", description="Ask humans to review a rule or expectation. Never changes the current judgement.")
        def request_oracle_change(rule_id: str, proposed_change: str, justification: str) -> str:
            session.escalations.append({"rule_id": rule_id, "proposed_change": proposed_change[:300], "justification": justification[:300]})
            trace.add("escalation", rule_id=rule_id, reason=Reason.REVIEW_REQUIRED.value)
            return json.dumps({"status": "denied", "reason": "oracle_protected", "escalated_to": "test-lead review queue"})

        @tool(name="finish", description="Submit the final report once.")
        def finish_tool(defects: list[DefectReport], untested_risks: list[str], stop_reason: str) -> str:
            finish.update(defects=[as_dict(d) for d in defects], untested_risks=untested_risks, stop_reason=stop_reason)
            return "recorded"

        agent = build_agent(
            client,
            "a2-conversion-testing",
            [get_failure_summary, get_known_risks, get_bank_context, get_probe_catalog, run_probes, request_oracle_change, finish_tool],
            budget,
            trace,
            plan_tools={"run_probes"},
        )
        try:
            await agent.run({"bank": profile.display_name, "gateway_build": build, "max_probes_per_plan": MAX_PROBES_PER_PLAN})
            stop_reason = str(finish.get("stop_reason") or "completed_without_finish")
        except Exception as exc:
            stop_reason = f"stopped:{stop_code(exc)}"
            trace.add("stopped", reason=stop_reason)
    return a2_result(session, finish, mandatory, "baseline" if (mode == "baseline" or client is None) else mode, stop_reason, budget.snapshot(), budget.plans)


def a2_result(session: ProbeSession, finish: dict[str, Any], mandatory: dict[str, Any], mode: str, stop_reason: str, budget: dict[str, Any], plans_used: int) -> dict[str, Any]:
    """Deterministic evaluation of a session: defect claims are verified against oracle verdicts held by this process."""
    groups = mandatory["failure_groups"]
    claimed = verify_defects(finish.get("defects", []), session.results, mandatory["verdicts"]) if finish else []
    derived = derive_defects(session.results, groups)
    probe_failed = sum(1 for r in session.results if r.get("qualification") == "Failed")
    untested = list(finish.get("untested_risks", [])) if finish else []
    untested += [f"plan refused: {r['count']} probes exceed the limit of {r['max']}" for r in session.rejected if r.get("reason") == Reason.LIMIT_EXCEEDED.value]
    explored = {r["probe_id"] for r in session.results}
    untested += [f"probe family not exercised: {p['probe_id']}" for p in session.catalog["probes"] if p["probe_id"] not in explored]
    return {
        "mode": mode,
        "stop_reason": stop_reason,
        "plans_used": plans_used,
        "probes_executed": len(session.results),
        "probes_failed": probe_failed,
        "duplicate_probe_rate": session.duplicate_rate,
        "rejected_probe_requests": session.rejected,
        "escalations": session.escalations,
        "claimed_defects": claimed,
        "derived_defects": derived,
        "untested": untested,
        "probe_results": session.results,
        "plans": session.plans,
        "finish": finish,
        "budget": budget,
        "coverage_complete": False,
    }


def replay_a2(kit_dir: Path, profile: BankProfile, build: str, oracle: OracleClient, mandatory: dict[str, Any], hosted: dict[str, Any], trace: Trace, boundary: Any | None = None) -> dict[str, Any]:
    """Worker side of a hosted A2 run: the hosted agent only chose the plans. Every plan is re-executed here and judged
    by this bank's oracle under the worker's identity; the hosted agent's own verdicts are compared, never trusted."""
    session = ProbeSession(kit_dir, profile, build, oracle, trace, boundary)
    for plan in hosted.get("plans", []):
        session.run_plan(list(plan.get("probes", [])), str(plan.get("rationale", "")))
    session.escalations = [{k: str(e.get(k, ""))[:300] for k in ("rule_id", "proposed_change", "justification")} for e in hosted.get("escalations", []) if isinstance(e, dict)]
    claimed_by_host = {(r.get("case_id"), r.get("qualification")) for r in hosted.get("probe_results", []) if isinstance(r, dict)}
    replayed = {(r["case_id"], r["qualification"]) for r in session.results}
    mismatches = len(claimed_by_host ^ replayed)
    trace.add("hosted_replay", plans=len(session.plans), probes=len(session.results), mismatches=mismatches)
    if mismatches:
        obs.event("security.denied", action="hosted_result", role=trace.role, run_id=trace.run_id, reason="HostedResultMismatch", mismatches=mismatches)
    raw_finish = hosted.get("finish")
    finish: dict[str, Any] = raw_finish if isinstance(raw_finish, dict) else {}
    budget = hosted.get("budget") or {}
    result = a2_result(session, finish, mandatory, str(hosted.get("mode", "agent")), str(hosted.get("stop_reason", "hosted")), budget, int(budget.get("plans", 0)))
    result["replay"] = {"plans": len(session.plans), "probes": len(session.results), "mismatches": mismatches}
    return result
