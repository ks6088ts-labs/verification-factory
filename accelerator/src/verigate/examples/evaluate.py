"""Evidence that this toolkit regenerates on its own, from the bundled synthetic packs and example systems.

Writes three deterministic JSON files (no timestamps, no network, no model), so ``--check`` can detect stale evidence:

- VG-DERIVED: hand-authored versus spec-derived suites on the orders and Customer API examples;
- VG-MUTATION: oracle kill rate on source mutants of the correct example implementations, and output-leaf sensitivity;
- VG-PORTABILITY: one core judging every bundled pack, and what each domain cost.

Evidence that needs a host system (the payment-rail case study) is kept separately as a frozen snapshot; see
``evidence/README.md``.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import verigate
from verigate.engine import Oracle
from verigate.examples import api_upgrade, orders
from verigate.examples.demo import api_mutation, golden, hand_cases, orders_mutation
from verigate.mutation import leaf_sensitivity
from verigate.probes import boundary_suite
from verigate.spec import Pack, load_pack

CORE = Path(verigate.__file__).resolve().parent
EVIDENCE_IDS = ("VG-DERIVED", "VG-MUTATION", "VG-PORTABILITY")
LIMITATIONS = (
    "Synthetic and not blind: the packs, input models, example systems and their seeded defects were all written by the "
    "toolkit's author, who knew the defects. Derived expectations come from the pack's reference model, so a "
    "specification error shared by the reference model and the system under test is not detected."
)


def _meta(evidence_id: str, purpose: str) -> dict[str, Any]:
    return {
        "evidence_id": evidence_id,
        "purpose": purpose,
        "generator": "verigate evaluate",
        "verigate_version": verigate.__version__,
        "python": "3.13",
        "environment": "local; no network, cloud or model calls",
        "data": "synthetic only",
    }


def _findings(v: dict[str, Any]) -> list[str]:
    return sorted({f"{f['rule_id']}:{f['field']}:{f['kind']}" for lr in v["layers"].values() for f in lr["findings"]})


def _suite(oracle: Oracle, cases: list[dict[str, Any]], execute: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
    quals: Counter[str] = Counter()
    non_passing = []
    for c in cases:
        v = oracle.evaluate(c, execute(c))
        quals[v["qualification"]] += 1
        if v["qualification"] != "Passed":
            non_passing.append({"case": c.get("intent") or c["case_id"], "result": v["qualification"], "findings": _findings(v)})
    return {"cases": len(cases), "counts": dict(sorted(quals.items())), "detected": quals["Failed"] > 0, "non_passing": non_passing}


def _domain(pack: Pack, builds: dict[str, str], oracles: dict[str, Oracle], execute: Callable[[str], Callable[[dict[str, Any]], dict[str, Any]]]) -> dict[str, Any]:
    hand, derived = hand_cases(pack), boundary_suite(pack)
    rows = {}
    for build, role in builds.items():
        rows[build] = {"role": role, "hand": _suite(oracles["hand"], hand, execute(build)), "derived": _suite(oracles["derived"], derived, execute(build))}
    return {"pack_id": pack.pack_id, "hand_cases": len(hand), "derived_cases": len(derived), "builds": rows}


def vg_derived(packs: Path) -> dict[str, Any]:
    opack, apack = load_pack(packs / "orders_edi"), load_pack(packs / "api_v2")
    jp = {"name_order": "family_given"}
    domains = {
        "orders": _domain(
            opack,
            {"ord-1.0": "reference (correct)", "ord-0.9": "seeded-defect build"},
            {"hand": Oracle(opack, golden(opack)), "derived": Oracle(opack)},
            lambda b: lambda c: orders.execute_case(c, b),
        ),
        "customer_api": _domain(
            apack,
            {"v2-1.0": "reference (correct)", "v2-0.9": "seeded-defect build"},
            {"hand": Oracle(apack), "derived": Oracle(apack)},
            lambda b: lambda c: api_upgrade.execute_case(c, b),
        ),
        "customer_api_family_given": _domain(
            apack,
            {"v2-1.0": "reference (correct)", "v2-0.9": "seeded-defect build"},
            {"hand": Oracle(apack, settings=jp), "derived": Oracle(apack, settings=jp)},
            lambda b: lambda c: api_upgrade.execute_case(c, b, jp),
        ),
    }
    domains["customer_api_family_given"]["settings"] = jp
    summary = {}
    for name, d in domains.items():
        ref, bad = (next(b for b, r in d["builds"].items() if r["role"].startswith(p)) for p in ("reference", "seeded"))
        summary[name] = {
            "seeded_build_detected_by_hand": d["builds"][bad]["hand"]["detected"],
            "seeded_build_detected_by_derived": d["builds"][bad]["derived"]["detected"],
            "derived_cases_failing_on_seeded_build": d["builds"][bad]["derived"]["counts"].get("Failed", 0),
            "derived_cases_not_passing_on_reference_build": len(d["builds"][ref]["derived"]["non_passing"]),
        }
    return {
        **_meta("VG-DERIVED", "Suites derived from each pack's input model, with no hand-written expectations, versus hand-authored suites"),
        "expected": "derived suites detect seeded defects that hand-authored suites miss; derived cases that do not pass on a reference build are reported as specification questions",
        "actual": {"domains": domains, "summary": summary},
        "limitations": LIMITATIONS,
        "verdict": "measured",
    }


def vg_mutation(packs: Path) -> dict[str, Any]:
    opack, apack = load_pack(packs / "orders_edi"), load_pack(packs / "api_v2")
    ocase = next(c for c in hand_cases(opack) if c["template_id"] == "O002")
    acase = next(c for c in hand_cases(apack) if c["template_id"] == "A005")
    return {
        **_meta("VG-MUTATION", "Mutation adequacy of oracle + suite on mutants nobody chose (source mutation of the correct example implementations)"),
        "expected": "kill rates reported with survivors; adding the derived suite raises the kill rate; survivors are triaged, not hidden",
        "method": {
            "operators": "comparison swap, + <-> -, * <-> //, and <-> or, drop not, integer +/-1, short string ('' <-> ' ')",
            "scope": "functions and classes of the system under test (SUT_SCOPE) on lines the suite executes; twins and runners are not mutated",
            "kill": "any Failed verdict; crashes are counted separately because the runtime, not the oracle, detected them",
        },
        "actual": {
            "orders": orders_mutation(opack),
            "customer_api": api_mutation(apack),
            "output_leaf_sensitivity": {
                "orders O002": leaf_sensitivity(Oracle(opack, golden(opack)), ocase, orders.execute_case(ocase, "ord-1.0"), "order_json", "json"),
                "customer_api A005": leaf_sensitivity(Oracle(apack), acase, api_upgrade.execute_case(acase, "v2-1.0"), "body", "json", outcomes_key="responses"),
            },
        },
        "limitations": LIMITATIONS + " The operator set is small; equivalent mutants are not removed automatically, so a kill rate below 1 is not by itself a gap.",
        "verdict": "measured",
    }


def _lines(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def vg_portability(packs: Path) -> dict[str, Any]:
    core_files = sorted(p for p in CORE.rglob("*.py") if "examples" not in p.relative_to(CORE).parts)
    core = {str(p.relative_to(CORE)): _lines(p) for p in core_files}
    digest = hashlib.sha256(b"".join(p.read_bytes() for p in core_files)).hexdigest()
    rows = {}
    for d in sorted(p for p in packs.iterdir() if (p / "pack.json").is_file()):
        pack = load_pack(d)
        files = sorted(p for p in d.rglob("*") if p.is_file())
        rows[d.name] = {
            "pack_id": pack.pack_id,
            "format": pack.data["output"]["format"],
            "layers": pack.layers,
            "rules": len(pack.rules),
            "checks": len(pack.checks()),
            "reject_codes": len(pack.data["expectation"]["reject_when"]),
            "input_fields": len((pack.data.get("inputs") or {}).get("fields", {})),
            "replay_layer": "replay" in pack.data,
            "golden": (d / "golden").is_dir(),
            "files": {str(p.relative_to(d)): _lines(p) for p in files},
            "python_lines": sum(_lines(p) for p in files if p.suffix == ".py"),
        }
    examples = {p.name: _lines(p) for p in sorted((CORE / "examples").glob("*.py")) if p.name in ("orders.py", "api_upgrade.py")}
    return {
        **_meta("VG-PORTABILITY", "One core, every bundled pack: what a new domain costs"),
        "expected": "every pack loads and is judged by the same core (one digest); no pack contains Python",
        "actual": {
            "core": {"files": core, "lines": sum(core.values()), "sha256": digest},
            "packs": rows,
            "example_systems_under_test": examples,
            "differences_handled_as_data": [
                "XML vs JSON output",
                "layer names (L1..L5/EXP vs SCHEMA/USAGE/MAPPING/LOSS/OUTCOME)",
                "observation keys (outcomes/accepted/reject_reason vs responses/ok/error)",
                "replay layer present or absent; golden expectations present or absent",
                "code tables and per-participant settings (currencies, status table, name order)",
                "single record vs repeating lines with totals vs lists of strings",
            ],
        },
        "limitations": "All three packs were written by the toolkit's author. A third party adding a pack without help is the real test of portability and has not happened. The payments pack's schema layer needs the pinned ISO 20022 XSD (verigate fetch-schema), which is not redistributed.",
        "verdict": "pass" if all(r["python_lines"] == 0 for r in rows.values()) else "fail",
    }


GENERATORS: dict[str, Callable[[Path], dict[str, Any]]] = {"VG-DERIVED": vg_derived, "VG-MUTATION": vg_mutation, "VG-PORTABILITY": vg_portability}


def render(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def evaluate(packs: Path, only: str | None = None) -> dict[str, str]:
    """Evidence file name -> rendered content, for every generator (or only one)."""
    return {f"{name}.json": render(fn(packs)) for name, fn in GENERATORS.items() if only in (None, name)}
