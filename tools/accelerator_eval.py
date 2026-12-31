"""Accelerator evidence: parity, spec-derived suites, mutation adequacy and portability across two domains (ADR-I11).

Writes EV-PARITY, EV-DERIVED, EV-MUTATION and EV-PORTABILITY JSON files. Deterministic and synthetic: no cloud, no model.
Run: uv run python tools/accelerator_eval.py --out build/evidence          (make accelerator-eval)
     uv run python tools/accelerator_eval.py --out docs/evidence/local     (promote after review)
     uv run python tools/accelerator_eval.py --sync-case-study             (copy promoted case-study evidence into the
                                                                            self-contained accelerator, ADR-I12)

These records need the case-study host (factory) and therefore live here, not in the accelerator. The accelerator keeps a
byte-identical, provenance-stamped snapshot in accelerator/evidence/case-study/; tests/test_accelerator_boundary.py fails
when the snapshot and the promoted originals disagree.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import platform
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "accelerator" / "packs"
CORE = ROOT / "accelerator" / "src" / "verigate"
EVAL_VERSION = "2026.11.25-1"
CASE_STUDY_DIR = ROOT / "accelerator" / "evidence" / "case-study"
# Promoted case-study records that the accelerator's documents cite, by their path in this repository.
CASE_STUDY_SOURCES = {
    "EV-PARITY.json": "docs/evidence/local/EV-PARITY.json",
    "EV-DERIVED.json": "docs/evidence/local/EV-DERIVED.json",
    "EV-MUTATION.json": "docs/evidence/local/EV-MUTATION.json",
    "EV-PORTABILITY.json": "docs/evidence/local/EV-PORTABILITY.json",
    "EV-ANALYSIS.json": "docs/evidence/local/EV-ANALYSIS.json",
    "EV-ORACLE.json": "docs/evidence/azure/EV-ORACLE.json",
    "EV-MODEL.json": "docs/evidence/azure/EV-MODEL.json",
    "EV-ACCESS-CLOUD.json": "docs/evidence/azure/EV-ACCESS-CLOUD.json",
    "EV-ORACLE.20261212.json": "docs/evidence/azure/EV-ORACLE.20261212.json",
    "EV-MODEL.20261212.json": "docs/evidence/azure/EV-MODEL.20261212.json",
    "EV-ACCESS-CLOUD.20261212.json": "docs/evidence/azure/EV-ACCESS-CLOUD.20261212.json",
    "EV-CLOUD-E2E-FIRST.20261212.json": "docs/evidence/azure/EV-CLOUD-E2E-FIRST.20261212.json",
    "EV-CLOUD-E2E.20261212.json": "docs/evidence/azure/EV-CLOUD-E2E.20261212.json",
    "EV-CLOUD-E2E.20261225.json": "docs/evidence/azure/EV-CLOUD-E2E.20261225.json",
    "EV-CLOUD-E2E.20261227.json": "docs/evidence/azure/EV-CLOUD-E2E.20261227.json",
    "EV-HOLDOUT.20261227.json": "docs/evidence/azure/EV-HOLDOUT.20261227.json",
    "EV-MODEL.20261227.json": "docs/evidence/azure/EV-MODEL.20261227.json",
    "EV-MODEL.20261231.json": "docs/evidence/azure/EV-MODEL.20261231.json",
    "EV-SELECT.20261231.json": "docs/evidence/azure/EV-SELECT.20261231.json",
    "EV-HOLDOUT.20261231.json": "docs/evidence/azure/EV-HOLDOUT.20261231.json",
    "EV-ACCESS-CLOUD.20261227.json": "docs/evidence/azure/EV-ACCESS-CLOUD.20261227.json",
    "EV-EGRESS.20261227.json": "docs/evidence/azure/EV-EGRESS.20261227.json",
    "EV-COST.20261227.json": "docs/evidence/azure/EV-COST.20261227.json",
    "EV-LOAD.20261227.json": "docs/evidence/azure/EV-LOAD.20261227.json",
    "EV-MONITOR-CLOUD.20261227.json": "docs/evidence/azure/EV-MONITOR-CLOUD.20261227.json",
    "EV-ALERTS.20261227.json": "docs/evidence/azure/EV-ALERTS.20261227.json",
    "EV-ISOLATION.json": "docs/evidence/local/EV-ISOLATION.json",
    "EV-ANALYSIS-AZURE.json": "docs/evidence/local/EV-ANALYSIS-AZURE.json",
    "EV-HOLDOUT.20261231-azure.json": "docs/evidence/azure/EV-HOLDOUT.20261231-azure.json",
    "EV-THROTTLING.20261231-azure.json": "docs/evidence/azure/EV-THROTTLING.20261231-azure.json",
    "EV-LOAD.20261231-azure.json": "docs/evidence/azure/EV-LOAD.20261231-azure.json",
    "EV-MONITOR-CLOUD.20261231-azure.json": "docs/evidence/azure/EV-MONITOR-CLOUD.20261231-azure.json",
}
HIDDEN = {"bank-a": ["gw-a-2.2"], "bank-b": ["gw-b-1.3", "gw-b-1.3n", "gw-b-1.3a"]}
CORRECT = {"bank-a": "gw-a-2.1", "bank-b": "gw-b-1.4"}


def _meta(evidence_id: str, purpose: str, refs: list[str]) -> dict[str, Any]:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    return {
        "evidence_id": evidence_id,
        "requirements": refs,
        "purpose": purpose,
        "eval_version": EVAL_VERSION,
        "captured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": "local",
        "base_commit": commit,
        "python": platform.python_version(),
        "data": "synthetic only",
    }


def _write(out: Path, data: dict[str, Any]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{data['evidence_id']}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _findings(v: dict[str, Any]) -> list[str]:
    return sorted({f"{f['rule_id']}:{f['kind']}" for lr in v["layers"].values() for f in lr["findings"]})


# ---------------------------------------------------------------------- payments helpers


def _payments() -> dict[str, Any]:
    from factory.agents.probes import BASELINE_PLANS, build_probe_cases, load_catalog
    from factory.config import get_settings
    from factory.kit.suite import generate_suite
    from factory.oracle.engine import Oracle
    from factory.runtime import bank_profile
    from verigate import load_pack

    s = get_settings()
    pack = load_pack(PACKS / "payments_iso20022")
    banks = {}
    for bank in ("bank-a", "bank-b"):
        profile = bank_profile(bank)
        catalog = load_catalog(s.kit_dir)
        probes = [c for seq, p in enumerate([x for plan in BASELINE_PLANS for x in plan], start=1) for c in build_probe_cases(p, catalog, profile, seq)]
        banks[bank] = {"oracle": Oracle(s.kit_dir, s.golden_dir, bank), "suite": generate_suite(s.kit_dir, profile), "probes": probes}
    return {"pack": pack, "banks": banks}


def _run(oracle: Any, case: dict[str, Any], execute: Any) -> tuple[str, dict[str, Any] | None, str | None]:
    try:
        v = oracle.evaluate(case, execute(case))
        return v["qualification"], v, None
    except Exception as exc:
        return "Crashed", None, type(exc).__name__


# ---------------------------------------------------------------------- EV-PARITY


def ev_parity() -> dict[str, Any]:
    sys.path.insert(0, str(ROOT / "tools"))
    import oracle_parity

    frozen = json.loads((ROOT / "tests" / "fixtures" / "oracle_parity.json").read_text())
    t0 = time.perf_counter()
    current = oracle_parity.summarise(oracle_parity.corpus())
    changed = sorted(k for k, v in frozen["per_group"].items() if current["per_group"].get(k) != v)
    return {
        **_meta("EV-PARITY", "The declarative oracle reproduces every verdict of the hand-written payments oracle", ["US-06", "NFR-03", "ADR-I11"]),
        "expected": "identical canonical verdicts (qualification, layers, findings, notes, order) on the frozen corpus",
        "actual": {
            "verdicts": current["verdicts"],
            "groups": current["groups"],
            "changed_groups": changed,
            "frozen_sha256": frozen["sha256"],
            "current_sha256": current["sha256"],
            "seconds": round(time.perf_counter() - t0, 1),
            "corpus": "2 banks x 7 builds, 12 mutants per correct build, reference-only, missing XSD, baseline and extra probes, 9 malformed observations",
            "before": {"oracle_python_lines": 387, "files": ["src/factory/oracle/engine.py (302)", "src/factory/oracle/reference.py (85)"]},
            "after": {"oracle_python_lines": len((ROOT / "src" / "factory" / "oracle" / "engine.py").read_text().splitlines()), "rules_as_data": "kit/rules/demo-profile-v1.json"},
        },
        "verdict": "pass" if not changed and current["sha256"] == frozen["sha256"] else "fail",
    }


# ---------------------------------------------------------------------- EV-DERIVED


def ev_derived() -> dict[str, Any]:
    from factory.sut.runner import execute_case
    from verigate import Oracle as PackOracle
    from verigate.examples import orders
    from verigate.examples.demo import golden, hand_cases
    from verigate.probes import boundary_suite

    pay = _payments()
    derived = boundary_suite(pay["pack"])
    payments: dict[str, Any] = {"derived_cases": len(derived), "mandatory_cases_per_bank": 200, "builds": {}}
    for bank, b in pay["banks"].items():
        for build in [CORRECT[bank], *HIDDEN[bank]]:
            row: dict[str, Any] = {"role": "reference (correct)" if build == CORRECT[bank] else "hidden-defect build"}
            for label, cases in (("mandatory", b["suite"]), ("derived", derived)):
                quals = Counter()
                fails = []
                for c in cases:
                    q, v, crash = _run(b["oracle"], c, lambda c, build=build: execute_case(c, build))
                    quals[q] += 1
                    if q != "Passed":
                        fails.append({"case": c.get("intent") or c["case_id"], "result": crash or q, "findings": _findings(v) if v else []})
                row[label] = {"counts": dict(quals), "detected": quals["Failed"] + quals["Crashed"] > 0, "non_passing": fails if label == "derived" else fails[:5]}
            payments["builds"][f"{bank}/{build}"] = row
    pack = __import__("verigate").load_pack(PACKS / "orders_edi")
    hand, oderived = hand_cases(pack), boundary_suite(pack)
    g, ref = PackOracle(pack, golden(pack)), PackOracle(pack)
    orders_rows = {}
    for build in ("ord-1.0", "ord-0.9"):
        row = {"role": "reference (correct)" if build == "ord-1.0" else "seeded-defect build"}
        for label, cases, oracle in (("hand", hand, g), ("derived", oderived, ref)):
            quals = Counter()
            fails = []
            for c in cases:
                q, v, crash = _run(oracle, c, lambda c, build=build: orders.execute_case(c, build))
                quals[q] += 1
                if q != "Passed":
                    fails.append({"case": c.get("intent") or c["case_id"], "result": crash or q, "findings": _findings(v) if v else []})
            row[label] = {"counts": dict(quals), "detected": quals["Failed"] + quals["Crashed"] > 0, "non_passing": fails}
        orders_rows[build] = row
    hidden = [k for k, r in payments["builds"].items() if r["role"] == "hidden-defect build"]
    return {
        **_meta("EV-DERIVED", "Suites derived from the pack's input model, with no hand-written expectations, versus hand-authored suites", ["US-05", "US-09", "ADR-I11"]),
        "expected": "derived suites detect defects that hand-authored suites miss; non-passing derived cases on reference builds are reported as specification questions, not hidden",
        "actual": {
            "payments": payments,
            "orders": {"hand_cases": len(hand), "derived_cases": len(oderived), "builds": orders_rows},
            "summary": {
                "payments_hidden_builds_detected_by_mandatory": sum(payments["builds"][k]["mandatory"]["detected"] for k in hidden),
                "payments_hidden_builds_detected_by_derived": sum(payments["builds"][k]["derived"]["detected"] for k in hidden),
                "payments_hidden_builds": len(hidden),
                "payments_reference_builds_non_passing_derived_cases": {k: len(r["derived"]["non_passing"]) for k, r in payments["builds"].items() if r["role"].startswith("reference")},
                "orders_seeded_defects_detected_by_hand": orders_rows["ord-0.9"]["hand"]["detected"],
                "orders_seeded_defects_detected_by_derived": orders_rows["ord-0.9"]["derived"]["detected"],
            },
        },
        "limitations": "The input models were written by the same author after the seeded and hidden defects were known; this is not a blind evaluation. Derived expectations come from the pack's reference model, so a specification error shared by the reference model and the system under test is not detected.",
        "verdict": "measured",
    }


# ---------------------------------------------------------------------- EV-MUTATION


def ev_mutation() -> dict[str, Any]:
    import factory.sut.gateway as gw
    from factory.sut.runner import execute_case
    from verigate import load_pack
    from verigate.examples.demo import golden, hand_cases, orders_mutation
    from verigate.mutation import leaf_sensitivity, run_mutation
    from verigate.probes import boundary_suite

    pay = _payments()
    derived = boundary_suite(pay["pack"])
    passing_derived = {bank: [c for c in derived if _run(b["oracle"], c, lambda c, bank=bank: execute_case(c, CORRECT[bank]))[0] == "Passed"] for bank, b in pay["banks"].items()}
    payments = {}
    for label, extra in (("mandatory", ()), ("mandatory+baseline_probes", ("probes",)), ("mandatory+derived", ("derived",)), ("mandatory+baseline_probes+derived", ("probes", "derived"))):

        def suite(module: Any, extra: tuple[str, ...] = extra) -> list[str]:
            out = []
            for bank, b in pay["banks"].items():
                cases = b["suite"] + (b["probes"] if "probes" in extra else []) + (passing_derived[bank] if "derived" in extra else [])
                out += [b["oracle"].evaluate(c, execute_case(c, CORRECT[bank], gateway_cls=module.Gateway))["qualification"] for c in cases]
            return out

        r = run_mutation(inspect.getsource(gw), gw.__file__, "factory.sut._gateway_mutant", suite, gw, prefix="GW")
        payments[label] = {k: v for k, v in r.items() if k != "results"}
    first = pay["banks"]["bank-a"]["suite"][0]
    pay_leaf = leaf_sensitivity(pay["banks"]["bank-a"]["oracle"], first, execute_case(first, "gw-a-2.1"), "pacs008_xml", "xml")
    opack = load_pack(PACKS / "orders_edi")
    from verigate import Oracle
    from verigate.examples import orders

    ocase = next(c for c in hand_cases(opack) if c["template_id"] == "O002")
    ord_leaf = leaf_sensitivity(Oracle(opack, golden(opack)), ocase, orders.execute_case(ocase, "ord-1.0"), "order_json", "json")
    return {
        **_meta("EV-MUTATION", "Mutation adequacy of oracle + suite on mutants nobody chose (source mutation of the reference implementations)", ["NFR-02", "ADR-I11"]),
        "expected": "kill rates reported with survivors; a derived suite raises the kill rate; survivors are triaged, not hidden",
        "method": {
            "operators": "comparison swap, + <-> -, * <-> //, and <-> or, drop not, integer +/-1, short string ('' <-> ' ')",
            "scope": "functions executed by the suite on the correct builds (gateway.py for payments; validate/export/convert for orders, not the twins)",
            "kill": "any Failed verdict; crashes are counted separately because the runtime, not the oracle, detected them",
            "payments_derived_filter": f"derived cases that pass on the correct builds only: bank-a {len(passing_derived['bank-a'])}/{len(derived)}, bank-b {len(passing_derived['bank-b'])}/{len(derived)} (the rest are specification questions, see EV-DERIVED)",
        },
        "actual": {
            "payments": payments,
            "orders": orders_mutation(opack),
            "output_leaf_sensitivity": {"payments C001 (pacs.008)": pay_leaf, "orders O002 (JSON)": ord_leaf},
        },
        "limitations": "Mutation operators are a small fixed set; equivalent mutants are not removed automatically, so a kill rate below 1 does not by itself mean a gap. Seeded hand-written mutants (M01-M12) remain in EV-ORACLE.",
        "verdict": "measured",
    }


# ---------------------------------------------------------------------- EV-PORTABILITY


def _lines(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def ev_portability() -> dict[str, Any]:
    from verigate import load_pack

    core_files = sorted(p for p in CORE.rglob("*.py") if "examples" not in p.parts)
    core_digest = hashlib.sha256(b"".join(p.read_bytes() for p in core_files)).hexdigest()
    packs = {}
    for name in ("payments_iso20022", "orders_edi"):
        pack = load_pack(PACKS / name)
        files = sorted(p for p in (PACKS / name).rglob("*") if p.is_file())
        packs[name] = {
            "pack_id": pack.pack_id,
            "rules": len(pack.rules),
            "checks": len(pack.checks()),
            "reject_codes": len(pack.data["expectation"]["reject_when"]),
            "input_fields": len((pack.data.get("inputs") or {}).get("fields", {})),
            "format": pack.data["output"]["format"],
            "files": {str(p.relative_to(PACKS / name)): _lines(p) for p in files},
            "python_lines": sum(_lines(p) for p in files if p.suffix == ".py"),
        }
    adapters = {
        "case6_oracle_adapter": _lines(ROOT / "src" / "factory" / "oracle" / "engine.py"),
        "orders_example_sut_and_twin": _lines(CORE / "examples" / "orders.py"),
    }
    return {
        **_meta("EV-PORTABILITY", "One engine, two domains: what a new domain costs", ["ADR-I11"]),
        "expected": "both packs judged by the same core (identical digest); a pack contains no Python",
        "actual": {
            "core": {"files": {str(p.relative_to(CORE)): _lines(p) for p in core_files}, "sha256": core_digest, "lines": sum(_lines(p) for p in core_files)},
            "packs": packs,
            "host_code": adapters,
            "differences_handled_as_data": [
                "XML vs JSON output",
                "single transaction vs repeating lines with totals",
                "pacs.002 vs order-status replay",
                "currency decimals",
                "reject codes and their order",
            ],
        },
        "limitations": "Both packs were written by the author of the engine, and the orders pack was written alongside it; a third party adding a pack without help is the real test of portability and has not happened.",
        "verdict": "pass" if all(p["python_lines"] == 0 for p in packs.values()) else "fail",
    }


def case_study_provenance() -> dict[str, Any]:
    files = {}
    for name, source in CASE_STUDY_SOURCES.items():
        data = (ROOT / source).read_bytes()
        record = json.loads(data)
        files[name] = {
            "source_path": source,
            "sha256": hashlib.sha256(data).hexdigest(),
            "evidence_id": record["evidence_id"],
            "captured_at": record.get("captured_at"),
            "environment": record.get("environment"),
            "base_commit": record.get("base_commit"),
        }
    return {
        "source_repository": "ks6088ts-labs/verification-factory (migration and resilience verification factory, payment-rail reference implementation)",
        "note": "Frozen copies of evidence measured on the payment-rail case study. They need the case-study host system to regenerate and are not produced by `verigate evaluate`. Do not edit; resynchronise from the source repository.",
        "files": files,
    }


def sync_case_study() -> None:
    CASE_STUDY_DIR.mkdir(parents=True, exist_ok=True)
    for name, source in CASE_STUDY_SOURCES.items():
        (CASE_STUDY_DIR / name).write_bytes((ROOT / source).read_bytes())
    (CASE_STUDY_DIR / "PROVENANCE.json").write_text(json.dumps(case_study_provenance(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"case-study snapshot: {len(CASE_STUDY_SOURCES)} files -> {CASE_STUDY_DIR.relative_to(ROOT)}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="build/evidence")
    p.add_argument("--only", choices=["EV-PARITY", "EV-DERIVED", "EV-MUTATION", "EV-PORTABILITY"])
    p.add_argument("--sync-case-study", action="store_true", help="copy promoted case-study evidence into accelerator/evidence/case-study and exit")
    a = p.parse_args()
    if a.sync_case_study:
        sync_case_study()
        return
    out = Path(a.out)
    for name, fn in (("EV-PARITY", ev_parity), ("EV-DERIVED", ev_derived), ("EV-PORTABILITY", ev_portability), ("EV-MUTATION", ev_mutation)):
        if a.only and a.only != name:
            continue
        t0 = time.perf_counter()
        data = fn()
        _write(out, data)
        print(f"{name}: {data['verdict']} ({time.perf_counter() - t0:.0f} s)")


if __name__ == "__main__":
    main()
