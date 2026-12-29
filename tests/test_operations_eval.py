from __future__ import annotations

import json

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


def test_egress_probe_reports_a_timeout_without_calling_it_a_denial(monkeypatch):
    from factory import ops as probes

    monkeypatch.setattr(probes.socket, "getaddrinfo", lambda *_: [(None, None, None, "", ("192.0.2.1", 443))])

    def timeout(*_, **__):
        raise TimeoutError

    monkeypatch.setattr(probes.socket, "create_connection", timeout)
    result = probes.egress("example.test", "deny")
    assert [a["result"] for a in result["attempts"]] == ["timeout"]
    assert result["verdict"] == "measured"
