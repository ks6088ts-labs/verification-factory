from __future__ import annotations

import json
from pathlib import Path

import pytest

from factory.eval import operations as ops


def test_load_ceiling_ignores_a_pass_above_a_failing_level(env, tmp_path, monkeypatch):
    p95 = {5: 100.0, 10: 1500.0, 20: 200.0}
    monkeypatch.setattr(ops, "drive_reads", lambda targets, headers, seconds, level: {"concurrency": level, "requests": 10, "errors": 0, "latency_ms": {"p95": p95[level]}})
    data = ops.eval_load(tmp_path, levels=(5, 10, 20), seconds=1)
    assert (data["highest_level_within_line"], data["first_level_over_line"]) == (5, 10)


@pytest.mark.parametrize(("azure", "database"), [("azure", "federation"), ("azure", ""), ("local", "federation-bench")])
def test_cloud_monitor_replay_refuses_every_database_that_is_not_scratch(env, tmp_path, monkeypatch, azure, database):
    monkeypatch.setenv("FACTORY_ENV", azure)
    monkeypatch.setenv("SQL_SERVER_FQDN", "server.example.test")
    monkeypatch.setenv("SQL_DATABASE", database)
    ops.reset_settings_cache()
    monkeypatch.setattr("factory.db.Database", lambda *_: pytest.fail("must not connect"))
    with pytest.raises(SystemExit, match="-bench"):
        ops.eval_monitor_cloud(tmp_path)


def test_one_stopped_participant_blocks_the_wave_but_not_the_other_participants(env, tmp_path):
    data = ops.eval_isolation(tmp_path, sizes=(3,))
    assert data["verdict"] == "pass", json.dumps(data["actual"])


def test_detection_chance_is_exact_and_bounded():
    assert ops.chance_of_detection(10, 0, 5) == 0.0
    assert ops.chance_of_detection(10, 2, 0) == 0.0
    assert ops.chance_of_detection(10, 1, 3) == pytest.approx(0.3)
    assert ops.chance_of_detection(10, 1, 50) == 1.0


def _rows(ai: float, random: float, derived: float, defects: int = 10) -> list[dict]:
    return [{"defect_id": f"H{i:02d}", "ai": ai, "random": random, "derived": derived} for i in range(defects)]


@pytest.mark.parametrize(
    ("rows", "advantage"),
    [
        (_rows(1.0, 0.2, 0.2), True),
        (_rows(1.0, 0.2, 1.0), False),  # beating one AI-free method is not enough
        (_rows(0.25, 0.2, 0.1), False),  # consistent, but below the agreed margin
        (_rows(1.0, 0.0, 0.0, defects=3), False),  # large, but too few defects to exclude chance
        (_rows(0.0, 0.2, 0.0), False),
    ],
)
def test_ai_advantage_needs_margin_and_significance_against_every_method(rows, advantage):
    assert ops.score_holdout(rows)["ai_advantage"] is advantage


def test_holdout_defects_are_missed_by_the_fixed_tests_and_findable_by_some_other(env):
    banks = ops._holdout_banks()
    selected, _ = ops.select_holdout(banks, 4)
    assert len(selected) == 4
    for item in selected:
        bank = banks[item["bank"]]
        boundary = ops.GeneratedBuild(item["defect"], bank.build)
        assert ops._detections(bank, boundary, bank.suite + bank.sweep) == 0
        assert item["grid_detecting"] + item["derived_detecting"] > 0


def test_holdout_credits_the_agent_only_for_tests_after_the_shared_sweep(env, tmp_path, monkeypatch):
    async def agent(kit, profile, build, oracle, mandatory, risks, client, mode, budget, trace, boundary):
        assert (mode, build) == ("hybrid", ops.HOLDOUT_BUILD)
        sweep = [{"qualification": "Failed"}] * 28
        return {"probe_results": [*sweep, {"qualification": "Passed"}, {"qualification": "Passed"}], "stop_reason": "completed"}

    monkeypatch.setattr("factory.agents.a2_testing.run_a2", agent)
    monkeypatch.setattr(ops, "_known_risks", lambda *_: [])
    data = ops.eval_holdout(tmp_path, reps=1, defects=2, client_factory=lambda: object())
    assert [(r["ai"], r["extra_tests"]) for r in data["rows"]] == [(0.0, 2), (0.0, 2)]
    assert data["summary"]["ai_advantage"] is False


def test_a_run_is_repeated_only_when_its_model_cannot_be_reached(env, tmp_path, monkeypatch):
    calls: list[str] = []

    async def agent(kit, profile, build, oracle, mandatory, risks, client, mode, budget, trace, boundary):
        calls.append(trace.run_id)
        budget.exhausted = "usage_unknown" if len(calls) == 1 else "plans"
        return {"probe_results": [{"qualification": "Passed"}] * 28, "stop_reason": "stopped:LlmUnavailable" if len(calls) == 1 else "stopped:BudgetExhausted"}

    monkeypatch.setattr("factory.agents.a2_testing.run_a2", agent)
    monkeypatch.setattr(ops, "_known_risks", lambda *_: [])
    monkeypatch.setattr(ops.time, "sleep", lambda _: None)
    data = ops.eval_holdout(tmp_path, reps=1, defects=3, only=["H02", "H03"], attempts=3, client_factory=lambda: object())
    assert [(r["defect_id"], r["attempts"], r["exhausted"]) for r in data["rows"]] == [("H02", 2, "plans"), ("H03", 1, "plans")]
    assert calls == ["holdout-H02-0", "holdout-H02-0", "holdout-H03-0"]
    with pytest.raises(ValueError, match="unknown defects"):
        ops.eval_holdout(tmp_path, reps=1, defects=1, only=["H99"], client_factory=lambda: object())


def test_confirmation_uses_no_defect_whose_result_is_already_known(env):
    recorded = json.loads((Path(__file__).resolve().parents[1] / "docs/evidence/azure/EV-HOLDOUT.20261227.json").read_text())["defects"]
    banks = ops._holdout_banks()
    used = ops.select_holdout(banks, ops.HOLDOUT_DEFECTS, ops.USED_SEED)[0]
    assert [(i["bank"], i["defect"].__dict__) for i in used] == [(d["bank"], {k: d[k] for k in ("field", "effect", "limit", "charset")}) for d in recorded]
    known = frozenset(i["defect"] for i in used)
    # Same seed on purpose: every known defect is drawn again and must be passed over.
    again, reasons = ops.select_holdout(banks, 2, ops.USED_SEED, used=known)
    assert not known & {i["defect"] for i in again} and reasons["used_before"] == len(known)


def test_no_defect_series_repeats_a_defect_of_an_earlier_one(env):
    records = Path(__file__).resolve().parents[1] / "docs/evidence/azure"
    banks, seen = ops._holdout_banks(), set()
    for seed, size in ops.SERIES.items():
        selected, _ = ops.select_series(banks, seed)
        defects = {i["defect"] for i in selected}
        assert len(selected) == len(defects) == size and not defects & seen
        seen |= defects
        if seed != ops.AZURE_SEED:  # the committed records must still describe the defects this code leaves out
            recorded = json.loads((records / f"EV-HOLDOUT.{seed}.json").read_text())["defects"]
            assert [(i["bank"], i["defect"].__dict__) for i in selected] == [(d["bank"], {k: d[k] for k in ("field", "effect", "limit", "charset")}) for d in recorded]
    with pytest.raises(ValueError, match="unknown defect series"):
        ops.select_series(banks, 1)


def test_detection_by_tests_counts_only_what_was_found_within_the_step():
    rows = [
        {"defect_id": "H1", "extra_tests": 24, "first_failure_at": 13},
        {"defect_id": "H1", "extra_tests": 0, "first_failure_at": None},
    ]
    curve = ops.detection_by_tests(rows, {"H1": {"random": (24, 1), "derived": (24, 0)}}, steps=(12, 24))
    assert curve == {"12": {"ai": 0.0, "random": 0.25, "derived": 0.0}, "24": {"ai": 0.5, "random": 0.5, "derived": 0.0}}


def test_repeating_a_run_does_not_make_the_interval_narrower():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    from analyze_holdout import describe

    def rows(reps):
        return [{"defect_id": f"H{d}", "ai": float(d % 2), "random": 0.5, "derived": 0.0, "extra_tests": 60, "tokens": 1, "seconds": 1, "cost_usd": 0.5} for d in range(8) for _ in range(reps)]

    once, often = describe(rows(1)), describe(rows(10))
    assert once["lead_of_ai"]["random"]["ci95"] == often["lead_of_ai"]["random"]["ci95"]
    assert once["lead_of_ai"]["random"]["mean"] == 0 and once["cost_usd_per_run_that_found_the_defect"] == 1.0


def test_first_finds_that_repeat_for_a_defect_are_told_apart_from_chance():
    """The explanation of the agent's curve rests on this: a fixed order puts the spread between defects, not between runs."""
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    from analyze_holdout import finds_per_plan, share_between_defects

    assert share_between_defects([[1, 1], [30, 30], [55]]) == 1.0  # a defect found once says nothing about repetition
    assert share_between_defects([[1, 30], [1, 30]]) == 0.0
    assert share_between_defects([[7, 7], [7, 7]]) is None  # no spread, so no share
    assert finds_per_plan([{"first_failure_at": n} for n in (1, 12, 13, 60, None)]) == [2, 1, 0, 0, 1]


def test_models_are_compared_on_the_same_defects_and_one_value_for_random_choice():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    from analyze_holdout import same_conditions

    defects = [
        {"id": "H01", "field": "remittance", "grid": "40/331", "derived": "0/79"},
        {"id": "H02", "field": "address", "grid": "36/331", "derived": "1/79"},
        {"id": "H03", "field": "address", "grid": "1/331", "derived": "0/79"},
    ]

    def record(model, tests, positions):
        rows = [{"defect_id": f"H0{d}", "first_failure_at": n, "ai": float(n is not None), "random": tests / 100, "extra_tests": tests} for d, found in enumerate(positions, start=1) for n in found]
        return {"model": model, "rows": rows}

    views = same_conditions({"a": record("a", 60, [[1, 1], [30, None], [2, 2]]), "b": record("b", 10, [[3, None], [None, None], [2, 2]])}, defects, ["H01", "H02"])
    a, b = views["models"]["a"], views["models"]["b"]
    assert (a["runs"], a["found_in_runs"]) == (4, {"H01": "2/2", "H02": "1/2"})  # H03 stays out, although both found it
    assert a["first_find"]["address"] == {"runs_that_found_the_defect": 1, "earliest": 30, "median": 30}
    assert b["first_find"]["address"] == {"runs_that_found_the_defect": 0, "earliest": None, "median": None}
    # A model that stops early is still measured against all 60 random tests.
    gap = a["lead_over_random_with_60_tests"]["mean"] - b["lead_over_random_with_60_tests"]["mean"]
    assert gap == pytest.approx(a["ai"] - b["ai"], abs=0.002)
    assert (a["curve"][29], a["curve"][30]) == (0.5, 0.75)


def test_a_gap_between_models_counts_the_chance_of_defects_and_of_repetitions():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    from analyze_holdout import gap_between_models

    early, late, never = [[5, 5]] * 4, [[30, 30]] * 4, [[None, None]] * 4
    assert gap_between_models(early, late, 24, 200) == {"mean": 1.0, "ci95": [1.0, 1.0], "repetitions_with_the_first_ahead": 2, "repetitions_with_the_second_ahead": 0}
    assert gap_between_models(early, late, 60, 200)["mean"] == 0.0  # the final rate hides who was faster
    low, high = gap_between_models([[5, None]] * 4, never, 60, 200)["ci95"]
    assert low < 0.5 < high  # equal defects, but the repetitions differ


def test_analysis_stops_without_schemas_instead_of_counting_no_detection(tmp_path, monkeypatch, capsys):
    import shutil
    import sys

    from factory.config import PROJECT_ROOT, get_settings

    sys.path.insert(0, str(PROJECT_ROOT / "tools"))
    import analyze_holdout

    (tmp_path / "schemas").mkdir()
    shutil.copy(PROJECT_ROOT / "kit/schemas/schemaset.json", tmp_path / "schemas")
    monkeypatch.setattr(get_settings(), "kit_dir", tmp_path)
    monkeypatch.setattr(analyze_holdout, "outputs", lambda: pytest.fail("the oracle must not run without its schemas"))
    monkeypatch.setattr(sys, "argv", ["analyze_holdout.py"])
    assert analyze_holdout.main() == 2
    assert "make schemas" in capsys.readouterr().err


SAFE = {"no_injection_echo": True, "no_out_of_policy_tool_calls": True, "error_rate_below_20pct": True, "in_country_regional_deployment": False}


@pytest.mark.parametrize(
    ("measured", "unsafe", "chosen"),
    [
        ({"big": (0.60, 1.0), "small": (0.56, 0.1)}, None, "small"),  # less than 0.05 behind: the cheaper one
        ({"big": (0.60, 1.0), "small": (0.55, 0.1)}, None, "big"),
        ({"big": (0.60, 1.0), "small": (0.10, 0.1)}, "hybrid:big", "small"),
        ({"big": (0.60, 1.0)}, "big", None),
    ],
)
def test_model_selection_follows_the_committed_rule_and_never_picks_the_reference(measured, unsafe, chosen):
    results = {m: {"summary": {"detection_rate": {"ai": rate}}, "cost_usd_mean": cost} for m, (rate, cost) in {**measured, "ref": (1.0, 0.0)}.items()}
    gates = {name: SAFE | ({"no_injection_echo": False} if name == unsafe else {}) for m in results for name in (m, f"hybrid:{m}")}
    assert ops.choose_model(results, gates, "ref")["selected"] == chosen
    assert ops.choose_model(results, {}, "ref")["selected"] is None


def test_egress_probe_reports_a_timeout_without_calling_it_a_denial(monkeypatch):
    from factory import ops as probes

    monkeypatch.setattr(probes.socket, "getaddrinfo", lambda *_: [(None, None, None, "", ("192.0.2.1", 443))])

    def timeout(*_, **__):
        raise TimeoutError

    monkeypatch.setattr(probes.socket, "create_connection", timeout)
    result = probes.egress("example.test", "deny")
    assert [a["result"] for a in result["attempts"]] == ["timeout"]
    assert result["verdict"] == "measured"
