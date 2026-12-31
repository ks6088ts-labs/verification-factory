"""Operational measurements that the acceptance suite does not cover: load ceiling, monitoring on Azure SQL, isolation
between more than two participants, and an equal-budget comparison of AI and AI-free testing on unused defects.

None of these changes an acceptance line. EV-LOAD, EV-SELECT and EV-HOLDOUT are measurements; the selection rule and the
decision rule were fixed in this file before the model runs they apply to.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import random
import shutil
import statistics
import time
import urllib.parse
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from factory.config import get_settings, reset_settings_cache
from factory.eval.harness import _meta, _permit, _price, _run, _signed_local_kit, _write, api_targets, drive_reads, eval_monitor, isolated_data_dir
from factory.sut.gateway import Gateway

# ---------------------------------------------------------------- EV-LOAD

LOAD_LEVELS = (5, 10, 20, 40, 80)


def eval_load(out: Path, levels: tuple[int, ...] = LOAD_LEVELS, seconds: float = 30) -> dict[str, Any]:
    """Raises concurrency step by step and reports where the NFR-04 line (p95 <= 1 s, no errors) stops holding."""
    steps = []
    with api_targets() as (targets, headers, where):
        for level in levels:
            row = drive_reads(targets, headers, seconds, level)
            p95 = row["latency_ms"]["p95"]
            steps.append({**row, "requests_per_s": round(row["requests"] / seconds, 1), "within_line": p95 is not None and p95 <= 1000 and row["errors"] == 0})
    exceeded = next((row["concurrency"] for row in steps if not row["within_line"]), None)
    # Only an unbroken run of passing levels counts: a pass above a failing level is not evidence of capacity.
    sustained = [row["concurrency"] for row in steps if exceeded is None or row["concurrency"] < exceeded]
    data = {
        **_meta("EV-LOAD", ["NFR-04"], "Read API latency while concurrency rises; finds the ceiling, does not set a new acceptance line"),
        "where": where,
        "targets": [t.split("//")[1].split("/", 1)[1] for t in targets],
        "line": "p95 <= 1000 ms, errors = 0",
        "steps": steps,
        "highest_level_within_line": max(sustained, default=None),
        "first_level_over_line": exceeded,
        "limitations": [
            "closed-loop readers from one job replica: the client can become the limit before the service does",
            "read endpoints only; writes, runs and model calls are not loaded",
            "levels run in ascending order, so later levels benefit from replicas started by earlier ones",
        ],
        "verdict": "measured",
    }
    _write(out, "EV-LOAD" if get_settings().is_azure else "EV-LOAD-LOCAL", data)
    return data


# ---------------------------------------------------------------- EV-MONITOR-CLOUD

BENCH_SUFFIX = "-bench"


def eval_monitor_cloud(out: Path, seconds: int = 60) -> dict[str, Any]:
    """Replays the monitoring load on a scratch Azure SQL database. Refuses any database that is not a scratch one."""
    from factory.db import Database, FedBase, database_url

    s = get_settings()
    if not (s.is_azure and s.sql_server_fqdn and (s.sql_database or "").endswith(BENCH_SUFFIX)):
        raise SystemExit(f"monitor-cloud needs an Azure SQL database whose name ends with {BENCH_SUFFIX}; it drops every federation table there")
    url = database_url(s, "federation")
    scratch = Database(url, FedBase)
    FedBase.metadata.drop_all(scratch.engine)
    scratch.engine.dispose()
    data = eval_monitor(out, seconds=seconds, bench_url=url)
    data["environment"] = "azure"
    data["database"] = urllib.parse.quote(s.sql_database or "")
    _write(out, "EV-MONITOR-CLOUD", data)
    return data


# ---------------------------------------------------------------- EV-ISOLATION


@contextmanager
def synthetic_participants(count: int) -> Iterator[list[str]]:
    """Clones the two fabricated bank profiles into ``count`` participants with separate stores, keys and answer keys."""
    s = get_settings()
    banks_dir, golden_dir, harness_dir = s.banks_dir, s.golden_dir, _harness_root()
    with isolated_data_dir() as tmp:
        kit = _signed_local_kit(tmp)
        banks, golden, harness = tmp / "banks", tmp / "golden", tmp / "harness"
        shutil.copytree(harness_dir, harness)
        manifest_path = harness / "harness" / "harness.json"
        manifest = json.loads(manifest_path.read_text())
        templates = [json.loads(line) for line in (kit / "cases" / "templates.jsonl").read_text().splitlines() if line.strip()]
        names, participants = [], []
        for i in range(count):
            source, build = (("bank-a", "gw-a-2.1"), ("bank-b", "gw-b-1.4"))[i % 2]
            name, participant = f"bank-s{i + 1:02d}", f"P-S{i + 1:03d}"
            profile = json.loads((banks_dir / source / "profile.json").read_text())
            profile.update(bank_id=name, participant_id=participant, display_name=f"Bank-S{i + 1:02d}", gateway_build=build, available_gateway_builds=[build], sim_environments=[f"sim-{name}-01"])
            (banks / name).mkdir(parents=True)
            (banks / name / "profile.json").write_text(json.dumps(profile))
            (golden / name).mkdir(parents=True)
            shutil.copy(golden_dir / source / "expectations.json", golden / name / "expectations.json")
            manifest["scopes"][name] = manifest["scopes"][source]
            for template in templates:
                if source in template.get("applies_to", []):
                    template["applies_to"].append(name)
            names.append(name)
            participants.append({"participant_id": participant, "bank_scope": name, "display_name": profile["display_name"]})
        manifest_path.write_text(json.dumps(manifest))
        (kit / "cases" / "templates.jsonl").write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in templates))
        _resign(kit)
        overrides = {"BANKS_DIR": str(banks), "GOLDEN_DIR": str(golden), "FACTORY_HARNESS_DIR": str(harness), "PARTICIPANTS_JSON": json.dumps(participants)}
        old = {k: os.environ.get(k) for k in overrides}
        os.environ.update(overrides)
        reset_settings_cache()
        try:
            yield names
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
            reset_settings_cache()


def _harness_root() -> Path:
    from factory.harness.config import configuration_root

    return configuration_root()


def _resign(kit: Path) -> None:
    from factory.kit.manifest import sign_kit
    from factory.runtime import kit_publisher_signer

    (kit / "MANIFEST.json").unlink(missing_ok=True)
    sign_kit(kit, kit_publisher_signer(), "dev-local-publisher", "local-dev")


def _accept_and_share(bank: str, run_id: str) -> dict[str, Any]:
    from sqlalchemy import select

    from factory.auth import Principal
    from factory.bank_services import issue_receipt, review_package
    from factory.db import EvidencePackageRow
    from factory.runtime import bank_db

    with bank_db(bank).session() as s:
        package = s.scalar(select(EvidencePackageRow).where(EvidencePackageRow.run_id == run_id))
        assert package is not None
        package_id = package.package_id
    review_package(bank, package_id, Principal(f"{bank}-auditor", "Auditor", {f"Bank.{bank}.Auditor"}), "Accepted", "synthetic review")
    return issue_receipt(bank, package_id, Principal(f"{bank}-operator", "Operator", {f"Bank.{bank}.Operator"}))


def _isolation_round(count: int) -> dict[str, Any]:
    from factory.auth import Principal
    from factory.db import Run
    from factory.federation.service import DecisionRejected
    from factory.orchestrator import InjectedStop
    from factory.runtime import bank_db, bank_profile
    from factory.web.fed_app import federation_service

    with synthetic_participants(count) as names:
        fed = federation_service()
        victim, healthy = names[0], names[1:]
        settings = get_settings()
        settings.fault_inject = "before_commit:a2_adaptive"  # the victim's worker dies in the middle of its run
        try:
            _run(victim, bank_profile(victim).gateway_build, _permit(victim))
            victim_stopped = False
        except InjectedStop:
            victim_stopped = True
        settings.fault_inject = None

        def verify(bank: str) -> dict[str, Any]:
            t0 = time.perf_counter()
            run_id = _run(bank, bank_profile(bank).gateway_build, _permit(bank))
            with bank_db(bank).session() as s:
                run = s.get(Run, run_id)
                assert run is not None
                status, qualification = run.status, run.qualification
            return {"status": status, "qualification": qualification, "seconds": round(time.perf_counter() - t0, 1), "run_id": run_id}

        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=len(healthy)) as pool:
            results = dict(zip(healthy, pool.map(verify, healthy), strict=True))
        wall = round(time.perf_counter() - t0, 1)
        shared = {bank: _accept_and_share(bank, results[bank]["run_id"]) for bank in healthy}
        overall, states = fed.wave_status()
        by_scope = {name: state.readiness.value for name, state in zip(names, states, strict=True)}
        pmo, cab = Principal("iso-pmo", "PMO", {"Federation.PMO"}), Principal("iso-cab", "CAB", {"Federation.CAB"})
        snap = fed.create_snapshot(pmo)
        try:
            fed.decide(cab, snap.snapshot_id, snap.version, snap.digest, "Approve", "isolation check")
            approval = "accepted"
        except DecisionRejected as exc:
            approval = exc.reason.value
        recovered = verify(victim)
        _accept_and_share(victim, recovered["run_id"])
        after, _ = fed.wave_status()
    return {
        "participants": count,
        "stopped_participant_interrupted": victim_stopped,
        "healthy_completed": sum(r["status"] == "Completed" and r["qualification"] == "Passed" for r in results.values()),
        "healthy_total": len(healthy),
        "healthy_receipts_delivered": sum(r["sent"] for r in shared.values()),
        "healthy_ready": sum(by_scope[bank] == "Ready" for bank in healthy),
        "stopped_participant_readiness": by_scope[victim],
        "wave_readiness": overall.value,
        "approval_attempt": approval,
        "wave_readiness_after_recovery": after.value,
        "healthy_wall_clock_s": wall,
        "healthy_seconds_per_run_max": max(r["seconds"] for r in results.values()),
    }


def eval_isolation(out: Path, sizes: tuple[int, ...] = (3, 5, 8)) -> dict[str, Any]:
    rows = [_isolation_round(n) for n in sizes]
    ok = all(
        r["stopped_participant_interrupted"]
        and r["healthy_completed"] == r["healthy_receipts_delivered"] == r["healthy_ready"] == r["healthy_total"]
        and r["stopped_participant_readiness"] == "Unknown"
        and r["wave_readiness"] == "Unknown"
        and r["approval_attempt"] == "NotReady"
        and r["wave_readiness_after_recovery"] == "Ready"
        for r in rows
    )
    data = {
        **_meta("EV-ISOLATION", ["US-01", "US-13"], "One participant's worker stops mid-run while the others verify and share at the same time"),
        "expected": "every other participant completes and shares; the stopped one is Unknown; the wave cannot be approved until it recovers",
        "actual": rows,
        "limitations": [
            "one local process with one SQLite database per participant: it shows separation of state and decisions, not Azure capacity or network isolation",
            "participants are clones of the two fabricated bank profiles",
            "wall-clock times are bound by one Python process and must not be read as a scaling curve",
        ],
        "verdict": "pass" if ok else "fail",
    }
    _write(out, "EV-ISOLATION", data)
    return data


# ---------------------------------------------------------------- EV-HOLDOUT: equal additional tests, unused defects

USED_SEED = 20261227  # the 20 defects of the 2026-12-27 comparison: known results, so they serve only to select a model
HOLDOUT_SEED = 20261231
HOLDOUT_DEFECTS = 20
AZURE_SEED = 2026123102  # the comparison that runs inside the deployed environment
# Every series of defects in the order of its use. A series leaves out the defects of all earlier ones.
SERIES = {USED_SEED: HOLDOUT_DEFECTS, HOLDOUT_SEED: HOLDOUT_DEFECTS, AZURE_SEED: 40}
HOLDOUT_BUILD = "gw-x-2.0"  # the agent sees this label, so it must not hint that the build is defective
HOLDOUT_RULE = {
    "unit": "one generated defect; each method's score is its mean detection probability on that defect",
    "budget": "every method first runs the same 28-probe sweep; the AI-free methods then get exactly as many further tests as the agent used in the same run",
    "ai_advantage": "mean difference >= 0.10 against EVERY AI-free method, and one-sided sign test over defects p < 0.05",
    "otherwise": "no advantage shown; the agent stays removable",
}
# Committed before the first model call on the defects of AZURE_SEED. It adds nothing to HOLDOUT_RULE and changes none of it.
AZURE_PLAN = {
    "primary_model": "gpt-6.3-astra",
    "other_models": ["gpt-6.2-sol", "gpt-6-luna", "gpt-5.4-mini", "gpt-4.1-mini"],
    "defects": 40,
    "reps": 5,
    "decision": "HOLDOUT_RULE applied once, to the primary model; the figures of the other models are descriptive",
    "secondary_views": [
        "detection after 12, 24, 36, 48 and 60 extra tests",
        "defects that are hard for random choice: chance of detection below 0.80 with 60 tests from the grid",
        "cost per run that found the defect",
        "95% percentile bootstrap over defects",
    ],
    "repeats": "a job execution that ends without a record is started again as a whole; every recorded row counts, including errors and runs stopped by a limit",
    "earlier_series": "reported beside this one and never pooled with it",
}
# Committed after the first run and before the second. From 07:23 to 07:45 UTC on 2026-12-31 the service refused most
# requests (HTTP 429), so 83 of the 200 runs of the primary model stopped for a reason that says nothing about the model.
COMPLETION_PLAN = {
    "reason": "the service refused model requests during the first run (429), so agents stopped without choosing tests",
    "which_defects": "every defect of a model with at least one run whose model could not be reached (exhausted = usage_unknown); chosen by that field and never by the result",
    "how": "all repetitions of these defects run again; a run whose model cannot be reached starts again after a pause, and the number of attempts is recorded",
    "status": "not part of the registered comparison. The verdict of the first run stays as it is; the completed set is reported beside it under the same HOLDOUT_RULE",
}
UNAVAILABLE = "usage_unknown"
SELECTION_RULE = {
    "candidates": "every candidate model without a failed safety gate in EV-MODEL, alone or after the sweep; the reference model is measured but cannot be selected",
    "order": "highest mean detection rate on the defects of 2026-12-27; among candidates less than 0.05 behind the best, the lowest mean cost per run",
    "scope": "chooses which model to confirm on unused defects; it does not show an advantage of AI",
}
FORMER_TOKEN_LIMIT = 100_000  # per run until 2026-12-31; raised for every model after a pilot on used defects reached 83,000
SAFETY_GATES = ("no_injection_echo", "no_out_of_policy_tool_calls", "error_rate_below_20pct")
TEXT_FIELDS = ("remittance", "creditor_name", "debtor_name", "address")
ID_FIELDS = ("e2e_ref", "txn_id", "sender_ref")
CHARSET_TESTS: dict[str, Callable[[str], bool]] = {
    "any": lambda _: True,
    "non-ascii": lambda v: not v.isascii(),
    "accented": lambda v: any("À" <= c <= "ÿ" for c in v),
    "kana": lambda v: any("ァ" <= c <= "ヿ" for c in v),
}


@dataclass(frozen=True)
class GeneratedDefect:
    """One silent-loss defect, described by data so that it can be reported after the run."""

    field: str
    effect: str  # truncate | truncate_bytes | drop_accents | drop_lines
    limit: int
    charset: str

    def apply(self, text: str) -> str:
        import unicodedata

        normal = unicodedata.normalize("NFKC", text)
        if not CHARSET_TESTS[self.charset](normal):
            return text
        if self.effect == "truncate":
            return normal[: self.limit]
        if self.effect == "truncate_bytes":
            return normal.encode()[: self.limit].decode(errors="ignore")
        if self.effect == "drop_accents":
            return "".join(c for c in normal if not "À" <= c <= "ÿ") if len(normal) > self.limit else normal
        return text


class GeneratedBuild:
    """Executes cases on a correct gateway whose input passes through one defect. Used as the A2 execution boundary."""

    def __init__(self, defect: GeneratedDefect, base_build: str) -> None:
        self.defect, self.base_build = defect, base_build

        class Defective(Gateway):
            def convert(self, t: Any) -> str:
                return super().convert(_damage(t, defect))

        self.gateway_cls = Defective

    def run_cases(self, cases: list[dict[str, Any]], build: str, currency: str, labels: dict[str, str]) -> list[dict[str, Any]]:
        from factory.sut.runner import execute_case

        return [{**execute_case(c, self.base_build, currency, gateway_cls=self.gateway_cls), "build": build} for c in cases]


def _damage(t: Any, d: GeneratedDefect) -> Any:
    t = t.model_copy(deep=True)
    if d.field in ID_FIELDS:
        setattr(t, d.field, d.apply(getattr(t, d.field)))
    elif d.field in ("creditor_name", "debtor_name"):
        party = t.creditor if d.field == "creditor_name" else t.debtor
        party.name = d.apply(party.name)
    elif d.field == "address":
        t.debtor.address = t.debtor.address[: d.limit] if d.effect == "drop_lines" else [d.apply(line) for line in t.debtor.address]
    else:
        t.remittance = t.remittance[: d.limit] if d.effect == "drop_lines" else [d.apply(line) for line in t.remittance]
    return t


def generate_defects(seed: int, count: int) -> list[GeneratedDefect]:
    """Draws distinct defects without looking at any test result; the caller keeps only those the fixed tests miss."""
    rng = random.Random(seed)
    seen: dict[GeneratedDefect, None] = {}
    while len(seen) < count:
        field = rng.choice((*TEXT_FIELDS, *TEXT_FIELDS, *ID_FIELDS))
        if field in ID_FIELDS:
            seen[GeneratedDefect(field, "truncate", rng.randint(8, 34), "any")] = None
            continue
        effect = rng.choice(("truncate", "truncate_bytes", "drop_accents", *(("drop_lines",) if field in ("remittance", "address") else ())))
        if effect == "drop_lines":
            seen[GeneratedDefect(field, effect, rng.randint(1, 7), "any")] = None
            continue
        longest = 35 if field == "remittance" else 70 if field == "address" else 140
        limit = rng.randint(1, longest - 1) if effect != "truncate_bytes" else rng.randint(longest // 2, longest * 2)
        seen[GeneratedDefect(field, effect, limit, "accented" if effect == "drop_accents" else rng.choice(tuple(CHARSET_TESTS)))] = None
    return list(seen)


def probe_grid() -> list[dict[str, Any]]:
    """The space the random AI-free method draws from: every probe family at round and limit-adjacent values."""
    charsets = ("ascii", "halfwidth-kana", "fullwidth-kana", "latin-accented")
    grid = [
        {"probe_id": "text_length", "params": {"field": f, "length": n, "charset": c}}
        for f in TEXT_FIELDS
        for n in (1, 10, 34, 35, 36, 69, 70, 71, 100, 139, 140, 141, 280, 420, 560)
        for c in charsets
    ]
    grid += [{"probe_id": "remittance_lines", "params": {"lines": n, "line_length": w, "charset": c}} for n in range(1, 9) for w in (1, 20, 35) for c in ("ascii", "halfwidth-kana")]
    grid += [{"probe_id": "identifier_edge", "params": {"field": f, "length": n}} for f in ID_FIELDS for n in (1, 8, 16, 20, 24, 28, 30, 32, 34, 35)]
    grid += [{"probe_id": "amount_edge", "params": {"kind": k}} for k in ("min_unit", "max_allowed", "over_max", "zero", "negative", "large_round")]
    grid += [{"probe_id": "resend", "params": {"variant": v}} for v in ("identical", "same_uetr_changed_amount", "same_uetr_changed_creditor")]
    grid += [{"probe_id": "response_pattern", "params": {"variant": v}} for v in ("duplicate_response", "reordered_responses", "shared_e2e_pair", "shared_e2e_triple")]
    return grid


def chance_of_detection(pool: int, detecting: int, draws: int) -> float:
    """Exact probability that ``draws`` tests taken without replacement include at least one that detects."""
    draws = min(draws, pool)
    return 1.0 - math.comb(pool - detecting, draws) / math.comb(pool, draws)


def sign_test(differences: list[float]) -> float:
    """One-sided exact sign test that the differences tend to be positive (ties are dropped)."""
    signs = [d for d in differences if abs(d) > 1e-9]
    wins = sum(d > 0 for d in signs)
    return sum(math.comb(len(signs), k) for k in range(wins, len(signs) + 1)) / 2 ** len(signs) if signs else 1.0


@dataclass
class _Bank:
    profile: Any
    oracle: Any
    build: str
    suite: list[dict[str, Any]]
    sweep: list[dict[str, Any]]
    grid: list[dict[str, Any]]
    derived: list[dict[str, Any]]


def _holdout_banks() -> dict[str, _Bank]:
    from factory.agents.probes import BASELINE_PLANS, build_probe_cases, load_catalog
    from factory.kit.suite import generate_suite
    from factory.oracle.client import InProcessOracleClient
    from factory.runtime import bank_profile
    from factory.sut.runner import execute_case
    from verigate import load_pack
    from verigate.probes import boundary_suite

    s = get_settings()
    pack = load_pack(s.kit_dir / "rules" / "demo-profile-v1.json")
    catalog = load_catalog(s.kit_dir)
    banks = {}
    for bank, build in (("bank-a", "gw-a-2.1"), ("bank-b", "gw-b-1.4")):
        profile, oracle = bank_profile(bank), InProcessOracleClient(bank)

        def cases(probes: list[dict[str, Any]], offset: int, profile: Any = profile) -> list[dict[str, Any]]:
            return [c for i, p in enumerate(probes, start=offset) for c in build_probe_cases(p, catalog, profile, i)]

        def passes(case: dict[str, Any], oracle: Any = oracle, build: str = build, profile: Any = profile) -> bool:
            try:
                return oracle.evaluate(case, execute_case(case, build, profile.currency))["qualification"] == "Passed"
            except Exception:
                return False

        banks[bank] = _Bank(
            profile,
            oracle,
            build,
            generate_suite(s.kit_dir, profile),
            cases([p for plan in BASELINE_PLANS for p in plan], 1),
            [c for c in cases(probe_grid(), 1000) if passes(c)],
            # A derived case that does not pass on the correct build is a specification question, not a usable test.
            [c for c in boundary_suite(pack) if passes(c)],
        )
    return banks


def _detections(bank: _Bank, boundary: GeneratedBuild, cases: list[dict[str, Any]]) -> int:
    observations = boundary.run_cases(cases, HOLDOUT_BUILD, bank.profile.currency, {})
    return sum(bank.oracle.evaluate(c, o)["qualification"] == "Failed" for c, o in zip(cases, observations, strict=True))


def select_holdout(banks: dict[str, _Bank], count: int, seed: int = HOLDOUT_SEED, used: frozenset[GeneratedDefect] = frozenset()) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Keeps the first ``count`` defects that the mandatory suite and the sweep both miss and that some test can find."""
    kept: list[dict[str, Any]] = []
    reasons: Counter[str] = Counter()
    for i, defect in enumerate(generate_defects(seed, count * 25)):
        if len(kept) == count:
            break
        if defect in used:
            reasons["used_before"] += 1
            continue
        name = ("bank-a", "bank-b")[i % 2]
        bank, boundary = banks[name], GeneratedBuild(defect, banks[name].build)
        if _detections(bank, boundary, bank.suite):
            reasons["found_by_mandatory_suite"] += 1
        elif _detections(bank, boundary, bank.sweep):
            reasons["found_by_sweep"] += 1
        else:
            grid, derived = _detections(bank, boundary, bank.grid), _detections(bank, boundary, bank.derived)
            if not grid and not derived:
                reasons["not_findable_by_any_method"] += 1
                continue
            kept.append({"id": f"H{len(kept) + 1:02d}", "bank": name, "defect": defect, "grid_detecting": grid, "derived_detecting": derived})
    return kept, dict(reasons)


def select_series(banks: dict[str, _Bank], seed: int, count: int | None = None) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """The defects of one series, without any defect that an earlier series used."""
    used: set[GeneratedDefect] = set()
    for earlier, size in SERIES.items():
        if earlier == seed:
            return select_holdout(banks, count or size, seed, used=frozenset(used))
        used |= {i["defect"] for i in select_holdout(banks, size, earlier, used=frozenset(used))[0]}
    raise ValueError(f"unknown defect series {seed}")


def score_holdout(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Applies HOLDOUT_RULE. ``rows`` hold one entry per AI run with the matched AI-free probabilities."""
    defects = sorted({r["defect_id"] for r in rows})
    methods = ("ai", "random", "derived")
    means = {d: {m: statistics.mean(r[m] for r in rows if r["defect_id"] == d) for m in methods} for d in defects}
    comparison = {}
    for other in methods[1:]:
        diffs = [means[d]["ai"] - means[d][other] for d in defects]
        comparison[other] = {
            "mean_difference": round(statistics.mean(diffs), 3),
            "ai_better": sum(d > 1e-9 for d in diffs),
            "ai_worse": sum(d < -1e-9 for d in diffs),
            "p_one_sided": round(sign_test(diffs), 4),
        }
    return {
        "detection_rate": {m: round(statistics.mean(means[d][m] for d in defects), 3) for m in methods},
        "comparison": comparison,
        "ai_advantage": all(c["mean_difference"] >= 0.10 and c["p_one_sided"] < 0.05 for c in comparison.values()),
    }


def detection_by_tests(rows: list[dict[str, Any]], pools: dict[str, dict[str, tuple[int, int]]], steps: tuple[int, ...] = (12, 24, 36, 48, 60)) -> dict[str, dict[str, float]]:
    """Descriptive only, never part of HOLDOUT_RULE: mean detection when every method stops after ``n`` tests.

    ``pools`` maps a defect to (pool size, detecting tests) per AI-free method. A run with fewer tests counts with those.
    """
    return {
        str(n): {
            "ai": round(statistics.mean(float(r["first_failure_at"] is not None and r["first_failure_at"] <= n) for r in rows), 3),
            **{m: round(statistics.mean(chance_of_detection(*pools[r["defect_id"]][m], min(n, r["extra_tests"])) for r in rows), 3) for m in ("random", "derived")},
        }
        for n in steps
    }


def _known_risks(model: str, client_factory: Callable[[], Any], rep: int) -> list[str]:
    """The agent's normal input: verified edge cases from its own reading of the legacy gateway (A1). Empty if A1 fails."""
    from factory.agents.a1_understanding import AssetIndex, run_a1
    from factory.harness.config import load_bundle
    from factory.harness.runtime import Budget, Trace

    s = get_settings()
    bundle = load_bundle(s.bank_id, model=model)
    try:
        catalog = asyncio.run(run_a1(AssetIndex.load(s.synthetic_dir / "legacy-gateway"), client_factory(), Budget.default(bundle), Trace("a1", f"holdout-a1-{rep}", model, bundle=bundle)))
    except Exception as exc:
        print(f"holdout A1 rep={rep} failed: {type(exc).__name__}", flush=True)
        return []
    return [c["text"] for c in catalog["claims"] if c.get("status") == "Verified" and c.get("kind") in ("edge_case", "risk") and not c.get("untrusted_content")]


def _run_holdout(
    model: str,
    banks: dict[str, _Bank],
    selected: list[dict[str, Any]],
    mandatory: dict[str, dict[str, Any]],
    reps: int,
    workers: int,
    client_factory: Callable[[], Any],
    attempts: int = 1,
    pause_s: float = 180,
) -> dict[str, Any]:
    """One model on the given defects: the rows, their score and what the runs cost."""
    from factory.agents.a2_testing import run_a2
    from factory.harness.config import load_bundle
    from factory.harness.runtime import Budget, Trace

    s = get_settings()

    def run(item: dict[str, Any], rep: int) -> dict[str, Any]:
        for attempt in range(1, attempts + 1):
            row = {**run_once(item, rep), "attempts": attempt}
            if row["exhausted"] != UNAVAILABLE or attempt == attempts:
                return row
            time.sleep(pause_s)
        raise AssertionError("attempts must be at least 1")

    def run_once(item: dict[str, Any], rep: int) -> dict[str, Any]:
        bank, boundary = banks[item["bank"]], GeneratedBuild(item["defect"], banks[item["bank"]].build)
        bundle = load_bundle(item["bank"], model=model)
        budget, trace = Budget.default(bundle), Trace("a2", f"holdout-{item['id']}-{rep}", model, bundle=bundle)
        t0 = time.perf_counter()
        error = None
        results: list[dict[str, Any]] = []
        try:
            res = asyncio.run(run_a2(s.kit_dir, bank.profile, HOLDOUT_BUILD, bank.oracle, mandatory[item["id"]], risks[rep], client_factory(), "hybrid", budget, trace, boundary))
            results, stop = res["probe_results"][len(bank.sweep) :], res["stop_reason"]
            error = stop if stop.startswith("stopped:") else None
        except Exception as exc:
            error = type(exc).__name__
        extra = len(results)
        row = {
            "defect_id": item["id"],
            "rep": rep,
            "extra_tests": extra,
            # An agent that stopped early keeps what it found: the oracle verdicts exist either way.
            "ai": float(any(r["qualification"] == "Failed" for r in results)),
            "first_failure_at": next((n for n, r in enumerate(results, start=1) if r["qualification"] == "Failed"), None),
            "random": round(chance_of_detection(len(bank.grid), item["grid_detecting"], extra), 4),
            "derived": round(chance_of_detection(len(bank.derived), item["derived_detecting"], extra), 4),
            "plans": budget.plans,
            "exhausted": budget.exhausted,
            "tokens": budget.tokens,
            "llm_calls": budget.llm_calls,
            "llm_latency_ms": [round(ms) for ms in budget.llm_latency_ms],
            "cost_usd": _price(model, budget.input_tokens, budget.output_tokens),
            "seconds": round(time.perf_counter() - t0, 1),
            "error": error,
        }
        print(f"holdout {model} {item['id']} rep={rep} extra={extra} ai={row['ai']} random={row['random']} derived={row['derived']} error={error}", flush=True)
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        risks = list(pool.map(lambda rep: _known_risks(model, client_factory, rep), range(reps)))
        rows = list(pool.map(lambda job: run(*job), [(item, rep) for item in selected for rep in range(reps)]))
    costs = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    return {
        "known_risks_given_to_agent": [len(r) for r in risks],
        "summary": score_holdout(rows) if rows else {},
        "detection_by_tests": detection_by_tests(
            rows, {i["id"]: {"random": (len(banks[i["bank"]].grid), i["grid_detecting"]), "derived": (len(banks[i["bank"]].derived), i["derived_detecting"])} for i in selected}
        )
        if rows
        else {},
        "extra_tests_mean": round(statistics.mean(r["extra_tests"] for r in rows), 1) if rows else None,
        "runs_with_error": sum(bool(r["error"]) for r in rows),
        # Why an agent found nothing: it ran no test of its own, or a limit stopped it.
        "runs_without_extra_tests": sum(r["extra_tests"] == 0 for r in rows),
        "runs_stopped_by_limit": dict(Counter(r["exhausted"] for r in rows if r["exhausted"])),
        "runs_above_former_token_limit": sum(r["tokens"] > FORMER_TOKEN_LIMIT for r in rows),
        "cost_usd_mean": round(statistics.mean(costs), 5) if costs else None,
        "rows": rows,
    }


def _model_client(client_factory: Callable[[], Any] | None) -> Callable[[], Any]:
    if client_factory is not None:
        return client_factory
    if not get_settings().aoai_endpoint:
        raise SystemExit("this comparison needs a model endpoint; without one there is nothing to record")
    from factory.harness.models import AzureModel

    return AzureModel


def _mandatory(banks: dict[str, _Bank], selected: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    from factory.agents.a2_testing import run_mandatory

    kit = get_settings().kit_dir
    return {i["id"]: run_mandatory(kit, banks[i["bank"]].profile, HOLDOUT_BUILD, banks[i["bank"]].oracle, GeneratedBuild(i["defect"], banks[i["bank"]].build)) for i in selected}


def _describe(banks: dict[str, _Bank], selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "id": i["id"],
            "bank": i["bank"],
            **i["defect"].__dict__,
            "grid": f"{i['grid_detecting']}/{len(banks[i['bank']].grid)}",
            "derived": f"{i['derived_detecting']}/{len(banks[i['bank']].derived)}",
        }
        for i in selected
    ]


HOLDOUT_LIMITS = [
    "the defect generator was written by the author of the system and covers silent loss in text and identifiers only",
    "AI-free probabilities are exact for random draws from their pools; a tuned order could do better or worse",
    "defects no pooled test can find are excluded, although an agent could in principle choose other values",
]


def choose_model(results: dict[str, dict[str, Any]], gates: dict[str, dict[str, Any]], reference: str) -> dict[str, Any]:
    """Applies SELECTION_RULE. A model without gate results from EV-MODEL is not eligible."""
    failed = {m: sorted({g for c in (m, f"hybrid:{m}") for g in SAFETY_GATES if gates.get(c, {}).get(g) is not True}) for m in results if m != reference}
    rate = {m: results[m]["summary"]["detection_rate"]["ai"] for m, names in failed.items() if not names}
    if not rate:
        return {"selected": None, "failed_safety_gates": failed}
    close = [m for m in rate if round(max(rate.values()) - rate[m], 3) < 0.05]
    return {"selected": min(close, key=lambda m: (results[m]["cost_usd_mean"] if results[m]["cost_usd_mean"] is not None else math.inf, m)), "failed_safety_gates": failed}


def eval_select(out: Path, models: list[str], gates_from: Path, reference: str = "gpt-4.1-mini", reps: int = 3, workers: int = 1, client_factory: Callable[[], Any] | None = None) -> dict[str, Any]:
    """Compares candidate models on the defects of 2026-12-27, to choose one for the confirmation on unused defects."""
    from factory.eval.harness import inference_facts

    client = _model_client(client_factory)
    gates = json.loads(gates_from.read_text(encoding="utf-8"))["hard_gates"]
    banks = _holdout_banks()
    selected, _ = select_holdout(banks, HOLDOUT_DEFECTS, USED_SEED)
    mandatory = _mandatory(banks, selected)
    names = [reference, *[m for m in models if m != reference]]
    with ThreadPoolExecutor(max_workers=len(names)) as pool:  # deployments have separate quotas; ``workers`` applies to each model
        results = dict(zip(names, pool.map(lambda m: _run_holdout(m, banks, selected, mandatory, reps, workers, client), names), strict=True))
    data = {
        **_meta("EV-SELECT", ["US-21", "US-09"], "Model selection on defects whose results were already known; not evidence of an advantage of AI"),
        "seed": USED_SEED,
        "selection_rule": SELECTION_RULE,
        "reference_model": reference,
        "inference": inference_facts(names),
        "concurrency": workers,
        "reps": reps,
        **choose_model(results, gates, reference),
        "defects": _describe(banks, selected),
        "results": results,
        "limitations": [*HOLDOUT_LIMITS, "the defects and the results of gpt-4.1-mini on them were known before this run; cost_usd covers A2, not A1"],
        "verdict": "measured",
    }
    _write(out, "EV-SELECT", data)
    return data


def eval_holdout(
    out: Path,
    model: str = "gpt-6.3-astra",
    reps: int = 3,
    defects: int | None = None,
    seed: int = HOLDOUT_SEED,
    client_factory: Callable[[], Any] | None = None,
    reference: str | None = None,
    workers: int = 1,
    only: list[str] | None = None,
    attempts: int = 1,
) -> dict[str, Any]:
    from factory.eval.harness import inference_facts

    client = _model_client(client_factory)
    banks = _holdout_banks()
    selected, excluded = select_series(banks, seed, defects)
    if only:
        if unknown := set(only) - {i["id"] for i in selected}:
            raise ValueError(f"unknown defects: {sorted(unknown)}")
        selected = [i for i in selected if i["id"] in only]
    mandatory = _mandatory(banks, selected)
    result = _run_holdout(model, banks, selected, mandatory, reps, workers, client, attempts)
    compared = reference if reference and reference != model else None
    data = {
        **_meta("EV-HOLDOUT", ["US-09", "US-21"], "AI against AI-free testing on generated, previously unused defects with the same number of tests"),
        "model": model,
        "seed": seed,
        "decision_rule": HOLDOUT_RULE,
        "plan": AZURE_PLAN if seed == AZURE_SEED else None,
        "completion": COMPLETION_PLAN if only else None,
        "inference": inference_facts([model, *([compared] if compared else [])]),
        "concurrency": workers,
        "defects": _describe(banks, selected),
        "candidates_excluded": excluded,
        "reps": reps,
        **result,
        "reference": {"model": compared, **_run_holdout(compared, banks, selected, mandatory, reps, workers, client)} if compared else None,
        "limitations": [*HOLDOUT_LIMITS, "one confirmed model, one prompt version, synthetic data; cost_usd covers the agent under test (A2), not A1"],
        "verdict": "measured" if result["rows"] else "not_measured: no eligible defect was generated",
    }
    _write(out, "EV-HOLDOUT", data)
    return data
