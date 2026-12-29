"""End-to-end demonstrations of the pattern on the bundled synthetic packs, with no cloud and no model calls.

``run_demo`` (orders): two fictional sellers migrate to Order API v2; seller-east runs build ord-1.0, seller-west runs
ord-0.9 (seeded defects). It shows, in order: the hand-authored suite passing both; the spec-derived suite catching
seller-west; a fixed no-AI probe sweep; an unsupported agent claim staying Unverified; evidence-gated readiness; and
snapshot-bound approval refusing an agent, the snapshot creator and a non-Ready wave before two distinct humans approve
the corrected wave.

``run_api_demo`` (Customer API v2): two fictional tenants with different configuration (name order) run the same
facade. It shows that per-participant settings are part of the expectation, that the hand-authored suite misses three
seeded defects that the derived suite finds, and that readiness is judged per tenant.
"""

from __future__ import annotations

import inspect
import json
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from verigate.engine import Oracle
from verigate.governance import NOT_READY, READY, Actor, ApprovalBook, Decision, Evidence, Requirement, assess, combine
from verigate.mutation import run_mutation
from verigate.probes import ProbeSession, baseline_plans, boundary_suite, defect_signatures, probe_catalog, verify_claims
from verigate.spec import Pack, load_pack


def hand_cases(pack: Pack) -> list[dict[str, Any]]:
    path = pack.base_dir / "cases.jsonl"
    return [{**c, "case_id": c["template_id"]} for c in (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())]


def golden(pack: Pack) -> dict[str, Any]:
    return json.loads((pack.base_dir / "golden" / "expectations.json").read_text(encoding="utf-8"))


def _findings(v: dict[str, Any]) -> list[str]:
    return sorted({f"{f['rule_id']}:{f['field']}:{f['kind']}" for lr in v["layers"].values() for f in lr["findings"]})


def run_suite(oracle: Oracle, cases: list[dict[str, Any]], execute: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
    verdicts = [oracle.evaluate(c, execute(c)) for c in cases]
    counts = Counter(v["qualification"] for v in verdicts)
    return {
        "cases": len(cases),
        "passed": counts["Passed"],
        "failed": counts["Failed"],
        "undetermined": len(cases) - counts["Passed"] - counts["Failed"],
        "failures": [{"case_id": v["case_id"], "intent": c.get("intent"), "findings": _findings(v)} for c, v in zip(cases, verdicts, strict=True) if v["qualification"] != "Passed"],
    }


def _orders(build: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    from verigate.examples.orders import execute_case

    return lambda c: execute_case(c, build)


def default_packs_dir() -> Path | None:
    """The bundled packs when running from a source checkout (``<root>/packs``); None for an installed wheel."""
    candidate = Path(__file__).resolve().parents[3] / "packs"
    return candidate if (candidate / "orders_edi" / "pack.json").is_file() else None


def run_demo(packs_dir: Path, mutation: bool = False, now: datetime | None = None) -> dict[str, Any]:
    from verigate.examples import orders

    now = now or datetime(2026, 11, 25, tzinfo=UTC)
    pack = load_pack(packs_dir / "orders_edi")
    hand, derived = hand_cases(pack), boundary_suite(pack)
    with_golden, reference_only = Oracle(pack, golden(pack)), Oracle(pack)
    sellers = {"seller-east": "ord-1.0", "seller-west": "ord-0.9"}
    suites = {s: {"hand": run_suite(with_golden, hand, _orders(b)), "derived": run_suite(reference_only, derived, _orders(b))} for s, b in sellers.items()}

    # A fixed no-AI sweep through the same typed catalogue an agent would use, against seller-west.
    catalog = probe_catalog(pack)
    session = ProbeSession(pack, reference_only, lambda c: orders.execute_case(c, "ord-0.9"), catalog, max_plans=10)
    for plan in baseline_plans(catalog):
        session.run_plan(plan, "baseline sweep")
    over_limit = session.run_plan([{"probe_id": "resend", "params": {"variant": "identical"}}] * 13, "too many probes")
    signatures = defect_signatures(session.results)
    claims = verify_claims(
        [
            {"rule_id": "O-MAP-POST-01", "evidence_case_ids": [r["case_id"] for r in session.results if r["qualification"] == "Failed"][:3], "summary": "postal code loses leading zero"},
            {"rule_id": "O-LOSS-01", "evidence_case_ids": [session.results[0]["case_id"]], "summary": "ship-to name truncated (unsupported)"},
        ],
        session.results,
    )

    # Evidence-gated readiness: both suites are required and must be fresh.
    reqs = [Requirement("mandatory-suite", max_age=timedelta(hours=72)), Requirement("derived-suite", max_age=timedelta(hours=72))]

    def evidence(seller: str) -> list[Evidence]:
        out = []
        for name, key in (("mandatory-suite", "hand"), ("derived-suite", "derived")):
            r = suites[seller][key]
            outcome = "failed" if r["failed"] else "undetermined" if r["undetermined"] else "passed"
            out.append(Evidence(name, outcome, now - timedelta(hours=1)))
        return out

    readiness = {s: assess(reqs, evidence(s), now) for s in sellers}
    readiness_before = {s: {"status": a.status, "reasons": list(a.reasons)} for s, a in readiness.items()}
    wave = combine(a.status for a in readiness.values())

    book = ApprovalBook(approver_role="CAB", creator_role="PMO", quorum=2)
    pmo, cab1, cab2 = Actor("pmo-1", frozenset({"PMO", "CAB"})), Actor("cab-1", frozenset({"CAB"})), Actor("cab-2", frozenset({"CAB"}))
    agent = Actor("agent-a4", frozenset({"CAB"}), is_agent=True)
    attempts = []
    snap = book.freeze(pmo, {"wave": "W1", "readiness": wave, "participants": {s: a.status for s, a in readiness.items()}})
    for who, actor in (("agent", agent), ("creator", pmo), ("cab-1 on a NotReady wave", cab1)):
        try:
            book.decide(actor, snap.snapshot_id, snap.version, snap.digest, "Approve")
            attempts.append({"attempt": who, "result": "accepted"})
        except Decision as d:
            attempts.append({"attempt": who, "result": d.reason})

    # seller-west deploys the fixed build; new evidence invalidates the old snapshot.
    suites["seller-west (fixed)"] = {"hand": run_suite(with_golden, hand, _orders("ord-1.0")), "derived": run_suite(reference_only, derived, _orders("ord-1.0"))}
    book.invalidate("EVIDENCE_CHANGED")
    readiness["seller-west"] = assess(reqs, evidence("seller-west (fixed)"), now)
    wave_after = combine(a.status for a in readiness.values())
    snap2 = book.freeze(pmo, {"wave": "W1", "readiness": wave_after, "participants": {s: a.status for s, a in readiness.items()}})
    stale = snap
    for who, actor, target in (("cab-1 on the old snapshot", cab1, stale), ("cab-1", cab1, snap2), ("cab-1 again", cab1, snap2), ("cab-2", cab2, snap2)):
        try:
            s = book.decide(actor, target.snapshot_id, target.version, target.digest, "Approve")
            attempts.append({"attempt": who, "result": f"accepted ({s.status}, {len(s.approvals)}/{book.quorum})"})
        except Decision as d:
            attempts.append({"attempt": who, "result": d.reason})

    report: dict[str, Any] = {
        "pack": {"pack_id": pack.pack_id, "version": pack.version, "sha256": pack.sha256},
        "suites": suites,
        "probe_sweep": {
            "plans": len(session.plans),
            "probes": len(session.results),
            "failed": sum(r["qualification"] == "Failed" for r in session.results),
            "over_limit_plan": over_limit[0],
            "signatures": signatures,
            "untested": session.untested(),
        },
        "claims": [{k: c[k] for k in ("rule_id", "summary", "status")} for c in claims],
        "readiness_before_fix": readiness_before,
        "readiness_after_fix": {s: {"status": a.status, "reasons": list(a.reasons)} for s, a in readiness.items()},
        "wave_before_fix": wave,
        "wave_after_fix": wave_after,
        "approval_attempts": attempts,
        "final_snapshot": {"version": snap2.version, "status": snap2.status, "approvals": sorted(snap2.approvals)},
    }
    assert wave == NOT_READY and wave_after == READY
    if mutation:
        report["mutation"] = orders_mutation(pack)
    return report


def orders_mutation(pack: Pack) -> dict[str, Any]:
    from verigate.examples import orders

    out: dict[str, Any] = {}
    hand, derived = hand_cases(pack), boundary_suite(pack)
    for label, cases, oracle in (("hand", hand, Oracle(pack, golden(pack))), ("derived", derived, Oracle(pack)), ("hand+derived", hand + derived, Oracle(pack, golden(pack)))):

        def suite(module: Any, cases: list[dict[str, Any]] = cases, oracle: Oracle = oracle) -> list[str]:
            return [oracle.evaluate(c, orders.execute_case(c, "ord-1.0", converter_cls=module.Converter))["qualification"] for c in cases]

        r = run_mutation(inspect.getsource(orders), orders.__file__ or "orders.py", "verigate.examples._orders_mutant", suite, orders, prefix="ORD", scope=orders.SUT_SCOPE)
        out[label] = {k: v for k, v in r.items() if k != "results"}
    return out


# ---------------------------------------------------------------------- Customer API v2 (third domain)

API_TENANTS: dict[str, dict[str, Any]] = {
    "tenant-us": {"build": "v2-1.0", "settings": {}},
    "tenant-jp": {"build": "v2-0.9", "settings": {"name_order": "family_given"}},
}


def run_api_demo(packs_dir: Path, mutation: bool = False, now: datetime | None = None) -> dict[str, Any]:
    from verigate.examples import api_upgrade

    now = now or datetime(2026, 11, 25, tzinfo=UTC)
    pack = load_pack(packs_dir / "api_v2")
    hand, derived = hand_cases(pack), boundary_suite(pack)
    suites: dict[str, Any] = {}
    for tenant, t in API_TENANTS.items():
        oracle = Oracle(pack, settings=t["settings"])

        def execute(c: dict[str, Any], t: dict[str, Any] = t) -> dict[str, Any]:
            return api_upgrade.execute_case(c, t["build"], t["settings"])

        suites[tenant] = {"build": t["build"], "settings": t["settings"], "hand": run_suite(oracle, hand, execute), "derived": run_suite(oracle, derived, execute)}

    # The same correct build judged with the wrong participant settings fails: configuration is part of the evidence.
    jp = API_TENANTS["tenant-jp"]["settings"]
    mismatched = run_suite(Oracle(pack), hand, lambda c: api_upgrade.execute_case(c, "v2-1.0", jp))

    reqs = [Requirement("mandatory-suite", max_age=timedelta(hours=72)), Requirement("derived-suite", max_age=timedelta(hours=72))]
    readiness = {}
    for tenant, r in suites.items():
        ev = [
            Evidence(name, "failed" if r[key]["failed"] else "undetermined" if r[key]["undetermined"] else "passed", now - timedelta(hours=1))
            for name, key in (("mandatory-suite", "hand"), ("derived-suite", "derived"))
        ]
        a = assess(reqs, ev, now)
        readiness[tenant] = {"status": a.status, "reasons": list(a.reasons)}
    report: dict[str, Any] = {
        "pack": {"pack_id": pack.pack_id, "version": pack.version, "sha256": pack.sha256},
        "suites": suites,
        "tenant_jp_correct_build_judged_with_default_settings": {k: mismatched[k] for k in ("cases", "passed", "failed")},
        "readiness": readiness,
        "wave": combine(r["status"] for r in readiness.values()),
    }
    assert report["wave"] == NOT_READY
    if mutation:
        report["mutation"] = api_mutation(pack)
    return report


def api_mutation(pack: Pack) -> dict[str, Any]:
    from verigate.examples import api_upgrade

    out: dict[str, Any] = {}
    hand, derived = hand_cases(pack), boundary_suite(pack)
    oracle = Oracle(pack)
    for label, cases in (("hand", hand), ("derived", derived), ("hand+derived", hand + derived)):

        def suite(module: Any, cases: list[dict[str, Any]] = cases) -> list[str]:
            return [oracle.evaluate(c, api_upgrade.execute_case(c, "v2-1.0", facade_cls=module.Facade))["qualification"] for c in cases]

        r = run_mutation(inspect.getsource(api_upgrade), api_upgrade.__file__ or "api_upgrade.py", "verigate.examples._api_mutant", suite, api_upgrade, prefix="API", scope=api_upgrade.SUT_SCOPE)
        out[label] = {k: v for k, v in r.items() if k != "results"}
    return out
