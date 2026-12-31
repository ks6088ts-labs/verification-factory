"""Describe the AI comparisons with intervals, curves, waiting times and costs.

EV-ANALYSIS covers EV-HOLDOUT and EV-SELECT up to 2026-12-31, whose agents ran on a workstation or an earlier release.
EV-ANALYSIS-AZURE covers the records whose names end with .20261231-azure: the comparison and the end-to-end rounds that
ran inside the deployed environment.

It reads committed evidence, and runs the local simulator once for a build of the end-to-end rounds: no model call, no
new measurement on Azure. Nothing here changes a verdict. The decision rule of
EV-HOLDOUT was fixed before the runs; the intervals were not, so they are descriptive.

Usage:
    uv run python tools/analyze_holdout.py           # write the record and the chart in both languages
    uv run python tools/analyze_holdout.py --check   # fail when a written file differs from its sources
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from datetime import datetime
from functools import cache
from itertools import pairwise
from pathlib import Path
from typing import Any

from factory.agents.probes import MAX_PROBES_PER_PLAN as PLAN
from factory.config import get_settings
from factory.eval.operations import HOLDOUT_BUILD, GeneratedBuild, GeneratedDefect, _holdout_banks, chance_of_detection
from factory.kit.schemas import load_schema, schemaset
from factory.sut.runner import execute_case

ROOT = Path(__file__).resolve().parents[1]
AZURE = ROOT / "docs/evidence/azure"
RECORD = ROOT / "docs/evidence/local/EV-ANALYSIS.json"
AZURE_RECORD = ROOT / "docs/evidence/local/EV-ANALYSIS-AZURE.json"
RUN = "20261231-azure"
HARD = 0.80  # AZURE_PLAN: a defect is hard for random choice below this chance of detection with 60 tests
CHARTS = (ROOT / "site/images", ROOT / "accelerator/docs/figures")
SEED = 20261231
RESAMPLES = 20_000
MARGIN = 0.10
METHODS = ("ai", "random", "derived")
LAST = 60  # five plans of PLAN tests
SHUFFLES = 1_000
Rows = list[dict[str, Any]]


def read(name: str) -> dict[str, Any]:
    return json.loads((AZURE / f"{name}.json").read_text(encoding="utf-8"))


def interval(values: list[float]) -> list[float]:
    """95% percentile bootstrap of the mean. The unit is the defect: repetitions of one defect are not independent."""
    rng = random.Random(SEED)
    means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(RESAMPLES))
    return [round(means[int(0.025 * RESAMPLES)], 3), round(means[int(0.975 * RESAMPLES) - 1], 3)]


def describe(rows: Rows) -> dict[str, Any]:
    defects = sorted({r["defect_id"] for r in rows})
    means = {m: [statistics.fmean(r[m] for r in rows if r["defect_id"] == d) for d in defects] for m in METHODS}
    lead = {m: [a - b for a, b in zip(means["ai"], means[m], strict=True)] for m in METHODS[1:]}
    found = sum(r["ai"] for r in rows)
    costs = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    return {
        "defects": len(defects),
        "runs": len(rows),
        "runs_that_found_the_defect": int(found),
        "defects_found_in_every_run": sum(v == 1 for v in means["ai"]),
        "defects_found_in_no_run": sum(v == 0 for v in means["ai"]),
        "detection": {m: {"mean": round(statistics.fmean(v), 3), "ci95": interval(v)} for m, v in means.items()},
        "lead_of_ai": {m: {"mean": round(statistics.fmean(v), 3), "ci95": interval(v), "margin_reached": statistics.fmean(v) >= MARGIN} for m, v in lead.items()},
        "largest_possible_lead_over_random": round(1 - statistics.fmean(means["random"]), 3),
        "extra_tests_mean": round(statistics.fmean(r["extra_tests"] for r in rows), 1),
        "tokens_mean": round(statistics.fmean(r["tokens"] for r in rows)),
        "seconds_mean": round(statistics.fmean(r["seconds"] for r in rows), 1),
        "cost_usd_per_run": round(statistics.fmean(costs), 4),
        "cost_usd_per_run_that_found_the_defect": round(sum(costs) / found, 4) if found else None,
    }


def pools(defects: Rows) -> dict[str, dict[str, tuple[int, int]]]:
    def split(text: str) -> tuple[int, int]:
        hits, size = text.split("/")
        return int(size), int(hits)

    return {d["id"]: {"random": split(d["grid"]), "derived": split(d["derived"])} for d in defects}


def curve(rows: Rows, defects: Rows, last: int = 60) -> dict[str, list[float]]:
    """Mean detection after n = 0..last further tests; a run with fewer tests keeps what it had."""
    pool = pools(defects)
    return {
        "ai": [round(statistics.fmean(float(r["first_failure_at"] is not None and r["first_failure_at"] <= n) for r in rows), 4) for n in range(last + 1)],
        **{m: [round(statistics.fmean(chance_of_detection(*pool[r["defect_id"]][m], min(n, r["extra_tests"])) for r in rows), 4) for n in range(last + 1)] for m in METHODS[1:]},
    }


def random_tests_to_reach(defects: Rows, rate: float) -> int | None:
    pool = [p["random"] for p in pools(defects).values()]
    return next((n for n in range(max(size for size, _ in pool) + 1) if statistics.fmean(chance_of_detection(*p, n) for p in pool) >= rate), None)


banks = cache(_holdout_banks)


def share_between_defects(positions: list[list[int]]) -> float | None:
    """How much of the spread of the first finds lies between defects, and not between repetitions of one defect."""
    repeated = [values for values in positions if len(values) > 1]
    every = [n for values in repeated for n in values]
    total = sum((n - statistics.fmean(every)) ** 2 for n in every) if every else 0.0
    return 1 - sum((n - statistics.fmean(values)) ** 2 for values in repeated for n in values) / total if total else None


def finds_per_plan(rows: Rows) -> list[int]:
    return [sum(r["first_failure_at"] is not None and start < r["first_failure_at"] <= start + PLAN for r in rows) for start in range(0, LAST, PLAN)]


def ascii_tests_that_detect(defects: Rows) -> int:
    """Run the local simulator: how many ASCII text tests of the grid notice any of the defects."""
    hits = 0
    for d in defects:
        bank = banks()[d["bank"]]
        cases = [c for c in bank.grid if c["params"].get("charset") == "ascii"]
        build = GeneratedBuild(GeneratedDefect(d["field"], d["effect"], d["limit"], d["charset"]), bank.build)
        outputs = build.run_cases(cases, HOLDOUT_BUILD, bank.profile.currency, {})
        hits += sum(bank.oracle.evaluate(c, o)["qualification"] == "Failed" for c, o in zip(cases, outputs, strict=True))
    return hits


def shape(rows: Rows, defects: Rows) -> dict[str, Any]:
    """Why the curve of the agent bends: when each kind of defect is found first, against tests in a random order."""
    course, pool, rng = curve(rows, defects), pools(defects), random.Random(SEED)
    steps = range(0, LAST, PLAN)
    kinds: dict[str, list[dict[str, Any]]] = {}
    for d in defects:
        area = "payment_note" if d["field"] == "remittance" else "name_or_address"
        kinds.setdefault(f"{area}, {'accented letters only' if d['charset'] == 'accented' else 'kana as well'}", []).append(d)
    first = {d["id"]: [r["first_failure_at"] for r in rows if r["defect_id"] == d["id"] and r["first_failure_at"]] for d in defects}

    def shuffled() -> float:
        drawn: dict[str, list[int]] = {name: [] for name in pool}
        for r in rows:
            size, hits = pool[r["defect_id"]]["random"]
            position = min(rng.sample(range(1, size + 1), hits), default=size + 1)
            if position <= r["extra_tests"]:
                drawn[r["defect_id"]].append(position)
        return share_between_defects(list(drawn.values())) or 0.0

    control = sorted(shuffled() for _ in range(SHUFFLES))
    easy = RARITY[-1][0]
    easy_ones = [d for d in defects if pool[d["id"]]["random"][1] >= easy]

    def when_found(members: Rows) -> dict[str, Any]:
        found = [n for d in members for n in first[d["id"]]]
        return {
            "defects": len(members),
            "random_tests_for_an_even_chance": sorted(random_tests_to_reach([d], 0.5) or 0 for d in members),
            "earliest": min(found, default=None),
            "median": statistics.median(found) if found else None,
        }

    return {
        "status": "chosen after the runs; describes only. The tests that the agent chose were not saved, so their order is inferred from the first test that failed",
        "tests_per_plan": PLAN,
        "first_finds_per_plan": finds_per_plan(rows),
        "share_of_remaining_found_per_plan": {m: [round((course[m][n + PLAN] - course[m][n]) / (1 - course[m][n]), 3) for n in steps] for m in ("ai", "random")},
        "first_find_by_kind": {
            kind: {
                "defects": len(members),
                "runs": sum(r["defect_id"] in {d["id"] for d in members} for r in rows),
                "runs_that_found_the_defect": len(found := sorted(n for d in members for n in first[d["id"]])),
                "earliest": found[0] if found else None,
                "median": statistics.median(found) if found else None,
            }
            for kind, members in sorted(kinds.items())
        },
        "easy_defects": {
            "definition": f"at least {easy} tests of the grid detect the defect",
            "payment_note": when_found([d for d in easy_ones if d["field"] == "remittance"]),
            "name_or_address": when_found([d for d in easy_ones if d["field"] != "remittance"]),
        },
        "ascii_tests_of_the_grid_that_detect_any_defect": ascii_tests_that_detect(defects),
        "median_tests_of_the_grid_that_detect_a_defect": statistics.median(p["random"][1] for p in pool.values()),
        "share_of_spread_between_defects": {
            "agent": round(share_between_defects(list(first.values())) or 0.0, 3),
            "random_order": {"median": round(quantile(control, 0.5), 3), "p97_5": round(quantile(control, 0.975), 3), "simulations": SHUFFLES, "seed": SEED},
        },
    }


def analyse() -> dict[str, Any]:
    confirm, select, first, model = read("EV-HOLDOUT.20261231"), read("EV-SELECT.20261231"), read("EV-HOLDOUT.20261227"), read("EV-MODEL.20261231")
    new, old = confirm["model"], confirm["reference"]["model"]
    curves = {new: curve(confirm["rows"], confirm["defects"]), old: curve(confirm["reference"]["rows"], confirm["defects"])}
    ahead = [n for n, (a, b) in enumerate(zip(curves[new]["ai"], curves[new]["random"], strict=True)) if a > b]
    stays_ahead = next((n for n in ahead if all(m in ahead for m in range(n, 61))), None)
    blind = [d["id"] for d in confirm["defects"] if d["derived"].startswith("0/")]
    a1 = model["a1_summary"]
    return {
        "evidence_id": "EV-ANALYSIS",
        "requirements": ["US-09", "US-21"],
        "purpose": "Uncertainty, course and cost of the AI comparisons, computed from committed records without a new measurement",
        "environment": "local",
        "data": "synthetic only",
        "sources": {n: {"captured_at": r["captured_at"]} for n, r in (("EV-HOLDOUT.20261227", first), ("EV-HOLDOUT.20261231", confirm), ("EV-SELECT.20261231", select), ("EV-MODEL.20261231", model))},
        "method": {
            "unit": "one defect; its score is the mean over the repetitions",
            "interval": f"95% percentile bootstrap over defects, {RESAMPLES} resamples, seed {SEED}",
            "status": "descriptive and chosen after the runs; the verdict comes only from the decision rule in EV-HOLDOUT",
            "required_lead": MARGIN,
        },
        "unused_defects": {new: describe(confirm["rows"]), old: describe(confirm["reference"]["rows"])},
        "defects_with_known_results": {name: describe(result["rows"]) for name, result in select["results"].items()},
        "first_comparison_2026-12-27": {first["model"]: describe(first["rows"])},
        "course": {
            "curves": curves,
            "ai_stays_ahead_of_random_from_test": stays_ahead,
            "random_tests_needed_for_the_final_rate_of_ai": random_tests_to_reach(confirm["defects"], curves[new]["ai"][60]),
            "random_tests_needed_for_0.99": random_tests_to_reach(confirm["defects"], 0.99),
            "shape": shape(confirm["rows"], confirm["defects"]),
        },
        "derived_suite": {"defects_that_none_of_its_tests_can_find": len(blind), "ids": blind},
        "reading_the_old_system": {n: {"edge_case_recall": a1[n]["edge_case_recall_mean"], "cost_usd_per_run": a1[n]["cost_usd_mean"]} for n in select["results"]},
        "limitations": [
            "20 defects of one family (silent loss in text and identifiers), made by a generator that the author of the system wrote",
            "a percentile bootstrap over 20 values is approximate, most of all near 0 and 1",
            "random choice draws from a grid of 331 tests that the author designed; a poorer grid would find less",
            "one set of prompts and one reasoning setting; the harness ran on a workstation, only inference used Azure",
            "costs are list prices for the test agent only, unless a field says otherwise",
        ],
        "verdict": "measured",
    }


def quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[round(q * (len(ordered) - 1))]


def waiting(rows: Rows) -> dict[str, Any]:
    calls = [ms / 1000 for r in rows for ms in r["llm_latency_ms"]]
    seconds = [r["seconds"] for r in rows]
    return {
        "model_calls": len(calls),
        "call_seconds": {"p50": round(quantile(calls, 0.5), 1), "p95": round(quantile(calls, 0.95), 1)},
        "agent_run_seconds": {"p50": quantile(seconds, 0.5), "p95": quantile(seconds, 0.95)},
    }


EXPECTED = {("baseline", "bank-a"): "Passed", ("baseline", "bank-b"): "Failed", ("remediation", "bank-b"): "Passed"}


def rounds(records: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """End-to-end rounds of one mode: did every run reach the verdict its build deserves, how long and at what cost."""
    prices = json.loads((ROOT / "golden/eval/prices.japaneast.json").read_text(encoding="utf-8"))["per_1k_tokens"]
    correct, describing, testing, costs, tokens = 0, [], [], [], []
    for record in records.values():
        resumed = {(s["phase"], s["bank"]): s["at"] for s in record["steps"] if s["step"] == "operator resumes run with SimPermit"}
        price = prices[record["model"]]
        for step in record["steps"]:
            if step["step"] != "run finished":
                continue
            key, done, usage = (step["phase"], step["bank"]), step["committed_at"], step["usage"] or {}
            correct += step["qualification"] == EXPECTED[key]
            describing.append((datetime.fromisoformat(done["a1_understanding"]) - datetime.fromisoformat(step["created_at"])).total_seconds())
            testing.append((datetime.fromisoformat(done["finalize"]) - datetime.fromisoformat(resumed[key])).total_seconds())
            tokens.append(usage.get("tokens", 0))
            costs.append(usage.get("input_tokens", 0) / 1000 * price["input"] + usage.get("output_tokens", 0) / 1000 * price["output"])
    return {
        "rounds": len(records),
        "rounds_passed": sum(r["verdict"] == "pass" for r in records.values()),
        "errors_of_failed_rounds": sorted({e for r in records.values() for e in r["validation_errors"]}),
        "runs": len(tokens),
        "runs_with_the_expected_verdict": correct,
        "seconds_until_the_expert_can_review": {"p50": round(quantile(describing, 0.5)), "max": round(max(describing))},
        "seconds_from_resume_to_verdict": {"p50": round(quantile(testing, 0.5)), "max": round(max(testing))},
        "tokens_mean": round(statistics.fmean(tokens)),
        "cost_usd_per_run": round(statistics.fmean(costs), 4),
        "records": list(records),
    }


RARITY = ((1, 5), (6, 15), (16, 331))  # how many of the 331 tests in the grid detect a defect
FAULTY_BUILD, ITS_HIDDEN_PART = "gw-b-1.3", "gw-b-1.3n"


def by_rarity(rows: Rows, defects: Rows) -> list[dict[str, Any]]:
    out = []
    for low, high in RARITY:
        ids = {name for name, pool in pools(defects).items() if low <= pool["random"][1] <= high}
        chosen = [r for r in rows if r["defect_id"] in ids]
        out.append(
            {
                "grid_tests_that_detect_it": [low, high],
                "defects": len(ids),
                "runs": len(chosen),
                "runs_that_found_the_defect": int(sum(r["ai"] for r in chosen)),
                **({m: round(statistics.fmean(r[m] for r in chosen), 3) for m in ("ai", "random")} if chosen else {}),
            }
        )
    return out


def together(rows: Rows, defects: Rows) -> dict[str, Any]:
    """The whole derived suite (79 tests, more than one run may add) alone, and before the agent or random choice."""
    pool = pools(defects)
    found = {name: [r["ai"] for r in rows if r["defect_id"] == name] for name in pool}
    chance = {name: statistics.fmean(r["random"] for r in rows if r["defect_id"] == name) for name in pool}
    derived = {name for name, p in pool.items() if p["derived"][1]}
    return {
        "defects": len(pool),
        "whole_derived_suite": len(derived),
        "agent_in_every_run": sum(all(v) for v in found.values()),
        "whole_derived_suite_or_agent_in_every_run": sum(name in derived or all(v) for name, v in found.items()),
        "expected_detection": {
            "whole_derived_suite_then_agent": round(statistics.fmean(1.0 if n in derived else statistics.fmean(v) for n, v in found.items()), 3),
            "whole_derived_suite_then_random": round(statistics.fmean(1.0 if n in derived else p for n, p in chance.items()), 3),
        },
    }


def hidden_part_of_the_faulty_build() -> dict[str, Any]:
    """Run the local simulator: how many tests of the grid notice the second defect of the faulty build, on its own."""
    bank = banks()["bank-b"]
    count = lambda cases: sum(bank.oracle.evaluate(c, execute_case(c, ITS_HIDDEN_PART, bank.profile.currency))["qualification"] == "Failed" for c in cases)  # noqa: E731
    hits = count(bank.grid)
    return {
        "build": ITS_HIDDEN_PART,
        "mandatory_tests_that_notice_it": f"{count(bank.suite)}/{len(bank.suite)}",
        "fixed_sweep_tests_that_notice_it": f"{count(bank.sweep)}/{len(bank.sweep)}",
        "grid_tests_that_notice_it": f"{hits}/{len(bank.grid)}",
        "chance_that_60_random_tests_notice_it": round(chance_of_detection(len(bank.grid), hits, 60), 4),
    }


def faulty_build(trips: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"build": FAULTY_BUILD}
    for mode in ("hybrid", "baseline"):
        steps = [s["steps"]["a2_adaptive"] for r in trips.values() if r["ai_mode"] == mode for s in r["steps"] if s["step"] == "run finished" and (s["phase"], s["bank"]) == ("baseline", "bank-b")]
        named = [sorted({f"{d['rule_id']} {d['field']}" for d in s["derived_defects"]}) for s in steps]
        out[mode] = {
            "rounds": len(steps),
            "extra_tests": sorted({s["probes_executed"] for s in steps}),
            "extra_tests_that_failed": sorted({s["probes_failed"] for s in steps}),
            "defects_named_in_every_round": sorted(set.intersection(*map(set, named))),
            "defects_named_in_any_round": sorted(set.union(*map(set, named))),
        }
    return {**out, "second_defect_alone": hidden_part_of_the_faulty_build()}


def gap_between_models(first: list[list[int | None]], second: list[list[int | None]], tests: int, resamples: int = 5_000) -> dict[str, Any]:
    """First model minus second after ``tests`` tests. One list per defect, one entry per repetition.

    The bootstrap draws defects and then repetitions, so the interval holds the chance of both.
    """
    hits = [[[float(n is not None and n <= tests) for n in runs] for runs in model] for model in (first, second)]
    rng, size = random.Random(SEED), range(len(first))
    drawn = sorted(
        statistics.fmean(statistics.fmean(rng.choices(hits[0][d], k=len(hits[0][d]))) - statistics.fmean(rng.choices(hits[1][d], k=len(hits[1][d]))) for d in rng.choices(size, k=len(size)))
        for _ in range(resamples)
    )
    rounds = [statistics.fmean(a[r] for a in hits[0]) - statistics.fmean(b[r] for b in hits[1]) for r in range(len(first[0]))]
    return {
        "mean": round(statistics.fmean(rounds), 3),
        "ci95": [round(drawn[int(0.025 * resamples)], 3), round(drawn[int(0.975 * resamples) - 1], 3)],
        "repetitions_with_the_first_ahead": sum(r > 1e-9 for r in rounds),
        "repetitions_with_the_second_ahead": sum(r < -1e-9 for r in rounds),
    }


def same_conditions(records: dict[str, dict[str, Any]], defects: Rows, ids: list[str]) -> dict[str, Any]:
    """All models on the defects that none of them had to skip: same defects, repetitions and limit of LAST tests.

    An agent may stop before the limit, so random choice is given twice: with all LAST tests, which is one value for
    every model, and with the number of tests that the model used.
    """
    pool = pools([d for d in defects if d["id"] in ids])
    chance = {name: chance_of_detection(*p["random"], LAST) for name, p in pool.items()}
    areas = {"payment_note": {d["id"] for d in defects if d["field"] == "remittance"}, "address": {d["id"] for d in defects if d["field"] == "address"}}

    def of(record: dict[str, Any]) -> dict[str, Any]:
        rows = [row for row in record["rows"] if row["defect_id"] in ids]
        found = {name: [row["first_failure_at"] for row in rows if row["defect_id"] == name] for name in ids}
        lead = [statistics.fmean(n is not None for n in found[name]) - chance[name] for name in ids]
        first = {area: sorted(n for name in ids if name in members for n in found[name] if n is not None) for area, members in areas.items()}
        return {
            **{m: round(statistics.fmean(row[m] for row in rows), 3) for m in ("ai", "random")},
            "extra_tests_mean": round(statistics.fmean(row["extra_tests"] for row in rows), 1),
            "runs": len(rows),
            "runs_that_found_the_defect": sum(n is not None for values in found.values() for n in values),
            "lead_over_random_with_60_tests": {"mean": round(statistics.fmean(lead), 3), "ci95": interval(lead)},
            "found_in_runs": {name: f"{sum(n is not None for n in values)}/{len(values)}" for name, values in found.items()},
            "first_find": {area: {"runs_that_found_the_defect": len(v), "earliest": min(v, default=None), "median": statistics.median(v) if v else None} for area, v in first.items()},
            "curve": [round(statistics.fmean(n is not None and n <= last for values in found.values() for n in values), 4) for last in range(LAST + 1)],
        }

    return {
        "ids": ids,
        "random_with_60_tests": {
            "mean": round(statistics.fmean(chance.values()), 3),
            "by_defect": {name: round(v, 3) for name, v in chance.items()},
            "curve": [round(statistics.fmean(chance_of_detection(*p["random"], n) for p in pool.values()), 4) for n in range(LAST + 1)],
        },
        "random_with_60_tests_on_all_defects": round(statistics.fmean(chance_of_detection(*p["random"], LAST) for p in pools(defects).values()), 3),
        "random_tests_for_an_even_chance": {name: random_tests_to_reach([d for d in defects if d["id"] == name], 0.5) for name in ids},
        "whole_derived_suite_finds": [name for name in ids if pool[name]["derived"][1]],
        "gaps_between_neighbouring_models": {
            "status": "chosen after the runs; describes only, without a correction for several comparisons",
            **{
                f"{a['model']} minus {b['model']}": {
                    f"after_{n}_tests": gap_between_models(*([[row["first_failure_at"] for row in r["rows"] if row["defect_id"] == name] for name in ids] for r in (a, b)), tests=n) for n in (24, LAST)
                }
                for a, b in pairwise(records.values())
            },
        },
        "models": {r["model"]: of(r) for r in records.values()},
    }


def discussion(records: dict[str, dict[str, Any]], refused: dict[str, list[str]], primary: str, trips: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Views that docs/validation.md discusses. All were chosen after the runs, so they suggest questions and settle none."""
    azure, desk = records[f"EV-HOLDOUT.{RUN}"], read("EV-HOLDOUT.20261231")
    kept = [d for d in azure["defects"] if d["id"] not in refused[primary]]
    rows = [r for r in azure["rows"] if r["defect_id"] not in refused[primary]]
    shared = [d["id"] for d in azure["defects"] if not any(d["id"] in ids for ids in refused.values())]
    views = {"workstation": (desk["rows"], desk["defects"]), "azure_without_refusals": (rows, kept)}
    return {
        "status": "chosen after the runs; describes only",
        "by_rarity": {name: by_rarity(*view) for name, view in views.items()},
        "defects_missed_in_most_runs": [
            {**{k: d[k] for k in ("id", "field", "effect", "limit", "charset", "grid", "derived")}, "found_in_runs": f"{int(sum(found))}/{len(found)}"}
            for d in kept
            if statistics.fmean(found := [r["ai"] for r in rows if r["defect_id"] == d["id"]]) < 0.5
        ],
        "whole_derived_suite_first": {name: together(*view) for name, view in views.items()},
        "defects_that_every_model_could_test": same_conditions(records, azure["defects"], shared),
        "faulty_build_end_to_end": faulty_build(trips),
    }


def analyse_azure() -> dict[str, Any]:
    first = read(f"EV-HOLDOUT.{RUN}")
    plan, defects = first["plan"], first["defects"]
    names = [f"EV-HOLDOUT.{RUN}"] + [f"EV-HOLDOUT-{m.upper().replace('.', '-')}.{RUN}" for m in plan["other_models"]]
    records = {name: read(name) for name in names}
    if any(r["defects"] != defects or r["environment"] != "azure" or r["reps"] != plan["reps"] for r in records.values()):
        raise ValueError("the records of the comparison on Azure do not share defects, repetitions and environment")
    refused = {r["model"]: sorted({row["defect_id"] for row in r["rows"] if row["exhausted"] == "usage_unknown"}) for r in records.values()}
    hard = [name for name, pool in pools(defects).items() if chance_of_detection(*pool["random"], 60) < HARD]
    models = {
        r["model"]: {
            **describe(r["rows"]),
            "hard_for_random_choice": describe([row for row in r["rows"] if row["defect_id"] in hard]),
            "waiting": waiting([row for row in r["rows"] if row["exhausted"] != "usage_unknown"]),
            "runs_whose_model_refused_the_request": sum(row["exhausted"] == "usage_unknown" for row in r["rows"]),
            "defects_without_a_refusal": describe([row for row in r["rows"] if row["defect_id"] not in refused[r["model"]]]),
            **{key: r[key] for key in ("runs_with_error", "runs_stopped_by_limit", "runs_without_extra_tests")},
        }
        for r in records.values()
    }
    primary = plan["primary_model"]
    kept = [d for d in defects if d["id"] not in refused[primary]]
    every = curve(first["rows"], defects)
    clean = curve([row for row in first["rows"] if row["defect_id"] not in refused[primary]], kept)
    ahead = [n for n, (a, b) in enumerate(zip(clean["ai"], clean["random"], strict=True)) if a > b]
    trips = {path.stem: read(path.stem) for path in sorted(AZURE.glob(f"EV-CLOUD-E2E*.{RUN}.json"))}
    return {
        "evidence_id": "EV-ANALYSIS-AZURE",
        "requirements": ["US-09", "US-21"],
        "purpose": "Uncertainty, course, waiting time and cost of the AI comparison and the end-to-end rounds inside the deployed environment",
        "environment": "computed locally from records made on Azure",
        "data": "synthetic only",
        "sources": {name: {"captured_at": r["captured_at"], "host": r["host"]} for name, r in records.items()},
        "decision": {"model": primary, "rule": first["decision_rule"], **first["summary"]},
        "method": {
            "unit": "one defect; its score is the mean over the repetitions",
            "interval": f"95% percentile bootstrap over defects, {RESAMPLES} resamples, seed {SEED}",
            "status": "the views listed in the plan were fixed before the runs; the view without refusals, the waiting times and the end-to-end figures were added afterwards; none of them changes the verdict of the decision rule",
            "required_lead": MARGIN,
        },
        "defects": {"total": len(defects), "hard_for_random_choice": hard},
        "models": models,
        "refusals": {
            "what_happened": "from about 07:23 to 07:45 UTC the service refused about three quarters of the requests of the primary model (HTTP 429), while it processed about a tenth of the quota (EV-THROTTLING); the cause is not known",
            "defects_with_a_refused_run": refused,
            "status": "the view without these defects was chosen after the run and only describes; the decision counts every recorded run",
            "repeat": "a repeat of these defects was prepared (COMPLETION_PLAN) and stopped after a few minutes, before it wrote a record",
        },
        "course": {
            "all_defects": every,
            "defects_without_a_refusal": clean,
            "ai_stays_ahead_of_random_from_test": next((n for n in ahead if all(m in ahead for m in range(n, 61))), None),
            "random_tests_needed_for_the_final_rate_of_ai": random_tests_to_reach(kept, clean["ai"][60]),
            "shape": {
                **shape([row for row in first["rows"] if row["defect_id"] not in refused[primary]], kept),
                "first_finds_per_plan_by_model": {r["model"]: finds_per_plan([row for row in r["rows"] if row["defect_id"] not in refused[r["model"]]]) for r in records.values()},
            },
        },
        "end_to_end": {mode: rounds({n: r for n, r in trips.items() if r["ai_mode"] == mode}) for mode in ("hybrid", "baseline")},
        "discussion": discussion(records, refused, primary, trips),
        "limitations": [
            f"{len(defects)} defects of one family (silent loss in text and identifiers), made by a generator that the author of the system wrote",
            "refused requests stopped 83 of 200 runs of the primary model, 24 of gpt-6.2-sol and 5 of gpt-5.4-mini",
            "only the primary model was registered for the decision; the figures of the other models are descriptive",
            f"{plan['reps']} repetitions per defect, fewer than the 10 that guidance for randomised algorithms asks for",
            "random choice draws from a grid of 331 tests that the author designed; its result is calculated, not run",
            "costs are list prices without the discount for cached input tokens; the comparison counts the test agent only",
            "waiting times leave out refused runs, and hold for two agents at a time per model, and for one at a time with gpt-4.1-mini",
            "one account held every human role in the end-to-end rounds, and the script answered for the people at once",
        ],
        "verdict": "measured",
    }


TEXT = {
    "en": {
        "title": "Defects found as the number of extra tests grows",
        "x": "Extra tests in one run",
        "x_plan": "Extra tests in one run (plan: up to 12 tests that the AI chooses before it sees results)",
        "plan": "Plan {n}",
        "y": "Defects found",
        "ai": "AI, gpt-6.3-astra",
        "random": "Random choice",
        "derived": "Tests from the specification",
        "old": "AI, gpt-4.1-mini",
        "azure_ai": "AI",
        "azure_line": "{who}, {n} defects",
        "azure_title": "gpt-6.3-astra on Azure: defects found as the number of extra tests grows",
        "models_title": "Ten defects, five runs for each model: share found as the number of extra tests grows",
        "models_random": "Random choice",
        "models_alt": "Line chart. Five AI models and random choice on the same ten defects. After 60 tests: {listed}.",
        "azure_alt": "Line chart of the comparison inside the deployed environment. After 60 tests: {listed}.",
        "alt": "Line chart. With few tests, random choice finds more than gpt-6.3-astra. From test {cross} on, the model is ahead. After 60 tests: {ai}, {random}, {derived} and {old} percent.",
    },
    "ja": {
        "title": "追加の試験数と、見つけた欠陥の割合",
        "x": "1回の実行で追加した試験の数",
        "x_plan": "1回の実行で追加した試験の数（計画：AIが結果を見る前にまとめて選ぶ、最大12件の試験）",
        "plan": "計画{n}",
        "y": "見つけた欠陥の割合",
        "ai": "AI（gpt-6.3-astra）",
        "random": "無作為な選択",
        "derived": "仕様から作った試験",
        "old": "AI（gpt-4.1-mini）",
        "azure_ai": "AI",
        "azure_line": "{who}、{n}件",
        "azure_title": "Azure上でのgpt-6.3-astra：追加の試験数と、見つけた欠陥の割合",
        "models_title": "同じ欠陥10個、各モデル5回ずつ：追加の試験数と、見つけた欠陥の割合",
        "models_random": "無作為な選択",
        "models_alt": "折れ線グラフ。5つのAIモデルと無作為な選択を、同じ10個の欠陥で比べたもの。60件の時点では、{listed}。",
        "azure_alt": "デプロイした環境で行った比較の折れ線グラフ。60件の時点では、{listed}。",
        "alt": "折れ線グラフ。試験が少ないうちは、無作為な選択がgpt-6.3-astraを上回る。{cross}件目からはモデルが上回る。60件の時点では、順に{ai}、{random}、{derived}、{old}パーセント。",
    },
}


STYLE = "<style>text { font-family: 'Segoe UI', 'Hiragino Sans', 'Yu Gothic UI', 'Noto Sans JP', 'Helvetica Neue', Arial, sans-serif; font-size: 17px; fill: #4b5563; } .h { font-size: 20px; font-weight: 600; fill: #16202f; } .l { font-weight: 600; }</style>"


def draw(title: str, axis: str, plan: str | None, alt: str, lines: list[tuple[str, list[float], str, str]]) -> str:
    """One line per (label, values, colour, dash). Labels at the right end are moved apart when they would overlap.

    ``plan`` labels a band for every PLAN tests. Pass None when agents send smaller plans, because the bands would be wrong.
    """
    left, top, width, height = 84, 66, 660, 330
    x = lambda n: left + n / 60 * width  # noqa: E731
    y = lambda v: top + (1 - v) * height  # noqa: E731
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1060" height="462" viewBox="0 0 1060 462" role="img" aria-label="{alt}">',
        f"<title>{alt}</title>",
        STYLE,
        '<rect width="1060" height="462" fill="#ffffff"/>',
        f'<text x="20" y="34" class="h">{title}</text>',
    ]
    for i, n in enumerate(range(0, LAST, PLAN) if plan else ()):
        if i % 2:
            out.append(f'<rect x="{x(n):.1f}" y="{top}" width="{x(PLAN) - left:.1f}" height="{height}" fill="#eef2f7"/>')
        out.append(f'<text x="{x(n + PLAN / 2):.1f}" y="{top - 8}" text-anchor="middle">{str(plan).format(n=i + 1)}</text>')
    for tenth in range(0, 11, 2):
        out.append(
            f'<line x1="{left}" y1="{y(tenth / 10):.1f}" x2="{left + width}" y2="{y(tenth / 10):.1f}" stroke="#d6dde7"/><text x="{left - 10}" y="{y(tenth / 10) + 6:.1f}" text-anchor="end">{tenth * 10}%</text>'
        )
    for n in range(0, 61, 12):
        out.append(f'<text x="{x(n):.1f}" y="{top + height + 26}" text-anchor="middle">{n}</text>')
    out.append(f'<text x="{left + width / 2:.0f}" y="{top + height + 54}" text-anchor="middle">{axis}</text>')
    spots: dict[str, float] = {}
    free = 0.0
    for label, values, _, _ in sorted(lines, key=lambda line: -line[1][60]):
        spots[label] = free = max(y(values[60]) + 6, free + 22)
    for label, values, colour, dash in lines:
        points = " ".join(f"{x(n):.1f},{y(v):.1f}" for n, v in enumerate(values))
        out.append(f'<polyline points="{points}" fill="none" stroke="{colour}" stroke-width="3.5"{dash}/>')
        out.append(f'<text x="{left + width + 12}" y="{spots[label]:.1f}" class="l" style="fill:{colour}">{values[60] * 100:.0f}% {label}</text>')
    return "\n".join([*out, "</svg>"]) + "\n"


def chart(record: dict[str, Any], lang: str) -> str:
    text, curves = TEXT[lang], record["course"]["curves"]
    new, old = curves
    lines = [
        (text["ai"], curves[new]["ai"], "#1f5fa8", ""),
        (text["random"], curves[new]["random"], "#4b5563", ""),
        (text["derived"], curves[new]["derived"], "#1e7b34", ""),
        (text["old"], curves[old]["ai"], "#1f5fa8", ' stroke-dasharray="7 6"'),
    ]
    final = dict(zip(("ai", "random", "derived", "old"), (f"{values[60] * 100:.0f}" for _, values, _, _ in lines), strict=True))
    return draw(text["title"], text["x_plan"], text["plan"], text["alt"].format(**final, cross=record["course"]["ai_stays_ahead_of_random_from_test"]), lines)


def azure_chart(record: dict[str, Any], lang: str) -> str:
    """Solid: the defects whose runs could all reach the model. Dashed: all defects, which the decision rule counts."""
    text, course = TEXT[lang], record["course"]
    kept, total = record["models"][record["decision"]["model"]]["defects_without_a_refusal"]["defects"], record["defects"]["total"]
    dashed = ' stroke-dasharray="7 6"'
    lines = [
        (text["azure_line"].format(who=text["azure_ai"], n=kept), course["defects_without_a_refusal"]["ai"], "#1f5fa8", ""),
        (text["azure_line"].format(who=text["random"], n=kept), course["defects_without_a_refusal"]["random"], "#4b5563", ""),
        (text["azure_line"].format(who=text["azure_ai"], n=total), course["all_defects"]["ai"], "#1f5fa8", dashed),
        (text["azure_line"].format(who=text["random"], n=total), course["all_defects"]["random"], "#4b5563", dashed),
    ]
    listed = ", ".join(f"{label} {values[60] * 100:.0f}%" for label, values, _, _ in lines)
    return draw(text["azure_title"], text["x_plan"], text["plan"], text["azure_alt"].format(listed=listed), lines)


MODEL_COLOURS = {"gpt-6.3-astra": "#1f5fa8", "gpt-6.2-sol": "#0f8b8d", "gpt-6-luna": "#7b3fa0", "gpt-5.4-mini": "#b45309", "gpt-4.1-mini": "#b3261e"}


def models_chart(record: dict[str, Any], lang: str) -> str:
    """Every model under the same conditions, against one line for random choice with up to LAST tests."""
    text, common = TEXT[lang], record["discussion"]["defects_that_every_model_could_test"]
    lines = [(text["models_random"], common["random_with_60_tests"]["curve"], "#4b5563", ' stroke-dasharray="7 6"')]
    lines += [(name, row["curve"], MODEL_COLOURS[name], "") for name, row in common["models"].items()]
    listed = ", ".join(f"{label} {values[LAST] * 100:.0f}%" for label, values, _, _ in lines)
    return draw(text["models_title"], text["x"], None, text["models_alt"].format(listed=listed), lines)


def outputs() -> dict[Path, str]:
    record, azure = analyse(), analyse_azure()
    files = {RECORD: json.dumps(record, ensure_ascii=False, indent=1) + "\n", AZURE_RECORD: json.dumps(azure, ensure_ascii=False, indent=1) + "\n"}
    for folder in CHARTS:
        for lang, suffix in (("en", ""), ("ja", ".ja")):
            files[folder / f"detection-curve{suffix}.svg"] = chart(record, lang)
    for lang, suffix in (("en", ""), ("ja", ".ja")):
        files[CHARTS[1] / f"detection-curve-azure{suffix}.svg"] = azure_chart(azure, lang)
        files[CHARTS[0] / f"detection-curve-models{suffix}.svg"] = models_chart(azure, lang)
    return files


def missing_schemas(kit_dir: Path) -> list[str]:
    """Without the pinned XSDs the oracle answers Incomplete, which the counts above would report as 0 detections."""
    checked = {m["message"]: load_schema(kit_dir, m["message"])[1] for m in schemaset(kit_dir)["messages"]}
    return [f"{message}: {reason}" for message, reason in checked.items() if reason]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare the written files with their sources")
    check = parser.parse_args().check
    if missing := missing_schemas(get_settings().kit_dir):
        print("cannot run the oracle; run `make schemas` first", *missing, sep="\n", file=sys.stderr)
        return 2
    files = outputs()
    stale = [p for p, text in files.items() if not p.is_file() or p.read_text(encoding="utf-8") != text]
    if check:
        for path in stale:
            print(f"stale: {path.relative_to(ROOT)}; run `uv run python tools/analyze_holdout.py`", file=sys.stderr)
        return 1 if stale else 0
    for path in stale:
        path.write_text(files[path], encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
