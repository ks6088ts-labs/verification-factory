"""Tests for the domain-neutral core. All data is synthetic; no network, cloud or model calls."""

from __future__ import annotations

import ast
import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from verigate import Oracle, SpecError, load_pack, validate_pack
from verigate.examples import orders
from verigate.examples.demo import golden, hand_cases, orders_mutation, run_demo
from verigate.expr import Context, evaluate, validate
from verigate.governance import NOT_READY, READY, UNKNOWN, Actor, ApprovalBook, CharterRegistry, CharterViolation, Decision, Evidence, Requirement, assess, combine, lint_charter
from verigate.mutation import leaf_sensitivity, mutants
from verigate.probes import ProbeError, ProbeSession, baseline_plans, boundary_suite, build_probe_case, probe_catalog, verify_claims

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "packs"
CORE = ROOT / "src" / "verigate"


@pytest.fixture(scope="module")
def pack():
    return load_pack(PACKS / "orders_edi")


# ---------------------------------------------------------------- boundaries


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module:
            out.add(n.module)
        elif isinstance(n, ast.Import):
            out.update(a.name for a in n.names)
    return out


def test_core_is_domain_neutral_and_never_imports_examples_or_hosts():
    core = [p for p in CORE.rglob("*.py") if "examples" not in p.parts and p.name != "cli.py"]
    assert core
    for path in core:
        imported = _imports(path)
        assert not any(m.startswith(("factory", "verigate.examples")) for m in imported), path
        text = path.read_text().lower()
        for word in ("pacs", "iso 20022", "uetr", "bank", "orderid", "sku"):
            assert word not in text, (path.name, word)


def test_packs_contain_data_only():
    for path in PACKS.rglob("*"):
        if path.is_file():
            assert path.suffix in {".json", ".jsonl", ".md"}, path


# ---------------------------------------------------------------- expressions and specs


def test_expression_language_is_closed():
    with pytest.raises(SpecError):
        validate({"fn": "eval", "args": ["1+1"]})
    with pytest.raises(SpecError):
        validate({"input": "a", "fn": "len"})
    with pytest.raises(SpecError):
        validate({"fn": "matches", "args": [{"input": "a"}, "x" * 300]})
    deep: dict = {"const": 1}
    for _ in range(40):
        deep = {"fn": "not", "args": [deep]}
    with pytest.raises(SpecError):
        validate(deep)


def test_expression_semantics():
    ctx = Context(input={"a": {"b": [1, 2, 3]}, "s": " ＡＢ "}, params={"t": {"X": 1}})
    assert evaluate({"fn": "sum", "args": [{"map": {"over": {"input": "a.b"}, "do": {"fn": "mul", "args": [{"item": ""}, 2]}}}]}, ctx) == 12
    assert evaluate({"fn": "nfkc", "args": [{"input": "s"}]}, ctx) == "AB"
    assert evaluate({"input": "missing", "default": "d"}, ctx) == "d"
    with pytest.raises(KeyError):
        evaluate({"input": "missing"}, ctx)
    with pytest.raises(KeyError):
        evaluate({"fn": "lookup", "args": ["Y", {"param": "t"}]}, ctx)


def test_pack_validation_rejects_untraceable_checks(pack):
    data = copy.deepcopy(pack.data)
    data["stages"][0]["checks"][0]["rule_id"] = "NOT-DECLARED"
    with pytest.raises(SpecError, match="undeclared rule"):
        validate_pack(data)
    data = copy.deepcopy(pack.data)
    data["stages"][0]["checks"][0]["type"] = "python"
    with pytest.raises(SpecError, match="unknown check type"):
        validate_pack(data)
    data = copy.deepcopy(pack.data)
    data["code"] = "import os"
    with pytest.raises(SpecError, match="unknown top-level"):
        validate_pack(data)


# ---------------------------------------------------------------- engine on the orders pack


def test_hand_suite_passes_both_builds_but_derived_suite_catches_the_seeded_defects(pack):
    hand, derived = hand_cases(pack), boundary_suite(pack)
    g, ref = Oracle(pack, golden(pack)), Oracle(pack)
    for build in ("ord-1.0", "ord-0.9"):
        assert all(g.evaluate(c, orders.execute_case(c, build))["qualification"] == "Passed" for c in hand)
    assert all(ref.evaluate(c, orders.execute_case(c, "ord-1.0"))["qualification"] == "Passed" for c in derived)
    failed = {c["intent"] for c in derived if ref.evaluate(c, orders.execute_case(c, "ord-0.9"))["qualification"] == "Failed"}
    assert failed == {"boundary ship_to.postcode: all zeros", "boundary ship_to.postcode: leading zero", "boundary lines: items=50"}


def test_missing_or_altered_schema_is_incomplete_never_pass(pack, tmp_path):
    import shutil

    copy_dir = tmp_path / "pack"
    shutil.copytree(PACKS / "orders_edi", copy_dir)
    (copy_dir / "schemas" / "order-v2.schema.json").write_text("{}")
    oracle = Oracle(load_pack(copy_dir))
    case = boundary_suite(pack)[0]
    v = oracle.evaluate(case, orders.execute_case(case, "ord-1.0"))
    assert v["qualification"] == "Incomplete"
    assert v["layers"]["L1"]["note"] == "JSON Schema digest does not match pinned value"


def test_unparseable_output_and_oracle_errors(pack):
    oracle = Oracle(pack)
    case = boundary_suite(pack)[0]
    obs = orders.execute_case(case, "ord-1.0")
    bad = copy.deepcopy(obs)
    bad["outcomes"][0]["order_json"] = "{not json"
    assert oracle.evaluate(case, bad)["layers"]["L1"]["findings"][0]["kind"] == "unparseable"
    broken = {**case, "input": {k: v for k, v in case["input"].items() if k != "order_no"}}
    v = oracle.evaluate(broken, obs)
    assert v["qualification"] == "Incomplete"
    assert all(lr["outcome"] == "Error" for lr in v["layers"].values())


def test_golden_disagreement_is_recorded(pack):
    g = golden(pack)
    case = hand_cases(pack)[0]
    g = {**g, case["template_id"]: {"steps": [{"accepted": False, "reject_reason": "E-CUR"}]}}
    v = Oracle(pack, g).evaluate(case, orders.execute_case(case, "ord-1.0"))
    assert v["layers"]["EXP"]["note"] == "golden and reference model disagree; golden applied"
    assert v["qualification"] == "Failed"


def test_replay_detects_double_creation_and_regressed_status(pack):
    oracle = Oracle(pack, golden(pack))
    resend = next(c for c in hand_cases(pack) if c["template_id"] == "O010")
    obs = orders.execute_case(resend, "ord-1.0")
    obs["orders"]["ORD2026010"]["count"] = 2
    assert oracle.evaluate(resend, obs)["layers"]["L5"]["findings"][0]["rule_id"] == "O-RPL-01"
    reordered = next(c for c in hand_cases(pack) if c["template_id"] == "O012")
    obs = orders.execute_case(reordered, "ord-1.0")
    obs["statuses_by_key"] = {"ORD2026012": "RECEIVED"}
    assert oracle.evaluate(reordered, obs)["layers"]["L5"]["findings"][0]["rule_id"] == "O-RPL-02"


# ---------------------------------------------------------------- probes and claims


def test_probe_catalogue_is_typed_and_bounded(pack):
    catalog = probe_catalog(pack)
    assert {p["probe_id"] for p in catalog["probes"]} == {"text_length", "int_value", "digits_value", "enum_value", "list_length", "resend", "response_pattern"}
    with pytest.raises(ProbeError):
        build_probe_case(pack, catalog, {"probe_id": "text_length", "params": {"field": "ship_to.name", "length": 10_000, "charset": "ascii"}}, 1)
    with pytest.raises(ProbeError):
        build_probe_case(pack, catalog, {"probe_id": "shell", "params": {}}, 1)


def test_over_limit_plan_is_refused_whole_and_claims_need_evidence(pack):
    oracle = Oracle(pack)
    session = ProbeSession(pack, oracle, lambda c: orders.execute_case(c, "ord-0.9"))
    out = session.run_plan([{"probe_id": "resend", "params": {"variant": "identical"}}] * 13, "too many")
    assert out[0]["rejected"] == "LimitExceeded" and session.results == []
    for plan in baseline_plans(session.catalog)[:4]:
        session.run_plan(plan, "sweep")
    failed = [r["case_id"] for r in session.results if r["qualification"] == "Failed"]
    assert failed
    claims = verify_claims([{"rule_id": "O-MAP-POST-01", "evidence_case_ids": failed}, {"rule_id": "O-LOSS-01", "evidence_case_ids": failed}], session.results)
    assert [c["status"] for c in claims] == ["Verified", "Unverified"]
    assert session.run_plan([], "sixth plan")[0]["rejected"] == "PlanBudgetExhausted"


# ---------------------------------------------------------------- mutation


def test_mutants_cover_only_the_scoped_system_under_test():
    import inspect

    ms = mutants(inspect.getsource(orders), scope={"validate"})
    assert ms and all(m.operator in {"compare", "binop", "boolop", "not", "int", "str"} for m in ms)
    src_lines = inspect.getsource(orders).splitlines()
    start = next(i for i, line in enumerate(src_lines, start=1) if line.startswith("def validate"))
    end = next(i for i, line in enumerate(src_lines, start=1) if line.startswith("def _money"))
    assert all(start <= m.line < end for m in ms)


def test_output_leaf_sensitivity_lists_unconstrained_fields(pack):
    oracle = Oracle(pack, golden(pack))
    case = next(c for c in hand_cases(pack) if c["template_id"] == "O002")
    r = leaf_sensitivity(oracle, case, orders.execute_case(case, "ord-1.0"), "order_json", "json")
    assert r["constrained"] > 0
    assert set(r["unconstrained"]) <= {"lines[].description"} | set()


@pytest.mark.slow
def test_mutation_score_rises_with_the_derived_suite(pack):
    r = orders_mutation(pack)
    assert r["derived"]["oracle_kill_rate"] > r["hand"]["oracle_kill_rate"]


# ---------------------------------------------------------------- readiness, approval and charters


def test_readiness_unknown_is_never_ready():
    now = datetime(2026, 11, 25, tzinfo=UTC)
    reqs = [Requirement("suite", max_age=timedelta(hours=1)), Requirement("drill")]
    assert assess(reqs, [Evidence("suite", "passed", now)], now).status == UNKNOWN
    assert assess(reqs, [Evidence("suite", "passed", now - timedelta(hours=2)), Evidence("drill", "passed", now)], now).reasons == ("suite:STALE",)
    assert assess(reqs, [Evidence("suite", "failed", now), Evidence("drill", "passed", now, revoked=True)], now).status == NOT_READY
    assert assess(reqs, [Evidence("suite", "passed", now), Evidence("drill", "passed", now)], now).status == READY
    assert combine([]) == UNKNOWN
    assert combine([READY, UNKNOWN]) == UNKNOWN
    assert combine([UNKNOWN, NOT_READY]) == NOT_READY


def test_approval_binds_to_snapshot_and_needs_distinct_humans():
    book = ApprovalBook("CAB", "PMO", quorum=2)
    pmo, a, b = Actor("p", frozenset({"PMO", "CAB"})), Actor("a", frozenset({"CAB"})), Actor("b", frozenset({"CAB"}))
    snap = book.freeze(pmo, {"readiness": READY})
    for actor, digest, reason in ((Actor("x", frozenset({"CAB"}), is_agent=True), snap.digest, "AgentApproval"), (pmo, snap.digest, "SelfApproval"), (a, "0" * 64, "StaleVersion")):
        with pytest.raises(Decision) as exc:
            book.decide(actor, snap.snapshot_id, snap.version, digest, "Approve")
        assert exc.value.reason == reason
    book.decide(a, snap.snapshot_id, snap.version, snap.digest, "Approve")
    book.decide(b, snap.snapshot_id, snap.version, snap.digest, "Hold")
    assert snap.status == "Held" and not snap.approvals
    book.decide(a, snap.snapshot_id, snap.version, snap.digest, "Approve")
    book.decide(b, snap.snapshot_id, snap.version, snap.digest, "Approve")
    assert snap.status == "Approved"
    book.invalidate("EVIDENCE_CHANGED")
    assert snap.status == "Invalidated"


def test_charter_registry_and_lint():
    from dataclasses import dataclass

    @dataclass(frozen=True)
    class Entry:
        runtime_name: str
        tools: frozenset[str]
        hosts: frozenset[str]
        autonomy: str
        owner: str
        human_gate: str

    ok = Entry("explorer", frozenset({"run_probes"}), frozenset({"local"}), "L4", "Test lead", "Test lead reviews")
    bad = Entry("monitor", frozenset({"approve_wave"}), frozenset({"local"}), "L2", "monitor", "")
    reg = CharterRegistry([ok, bad])
    with pytest.raises(CharterViolation):
        reg.charter_for("explorer", {"run_probes", "shell"})
    with pytest.raises(CharterViolation):
        reg.require_host("explorer", "cloud")
    problems = lint_charter([ok, bad])
    assert lint_charter([ok]) == []
    assert len(problems) == 4


def test_demo_runs_end_to_end():
    report = run_demo(PACKS)
    assert report["wave_before_fix"] == NOT_READY and report["wave_after_fix"] == READY
    assert [a["result"] for a in report["approval_attempts"][:3]] == ["AgentApproval", "SelfApproval", "NotReady"]
    assert report["final_snapshot"]["status"] == "Approved"
    json.dumps(report)


def test_cli_validate_and_judge(tmp_path, capsys, pack):
    from verigate.cli import main

    assert main(["validate", str(PACKS / "orders_edi")]) == 0
    cases = hand_cases(pack)[:3]
    (tmp_path / "cases.jsonl").write_text("".join(json.dumps(c) + "\n" for c in cases))
    (tmp_path / "obs.jsonl").write_text("".join(json.dumps({"case_id": c["case_id"], "observation": orders.execute_case(c, "ord-1.0")}) + "\n" for c in cases[:2]))
    capsys.readouterr()
    code = main(["judge", str(PACKS / "orders_edi"), "--cases", str(tmp_path / "cases.jsonl"), "--observations", str(tmp_path / "obs.jsonl")])
    summary = json.loads(capsys.readouterr().out)
    assert code == 1  # one case was never observed: Incomplete, not Passed
    assert summary["summary"] == {"Passed": 2, "Incomplete": 1}
    assert summary["not_observed"] == [cases[2]["case_id"]]
