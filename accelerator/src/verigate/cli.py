"""verigate command line: validate packs, derive suites and probe catalogues, judge recorded observations, measure the
oracle, and run the bundled synthetic examples.

Exit codes: 0 success; 1 a pack is invalid, a judged case did not pass (``judge``) or evidence is stale
(``evaluate --check``); 2 usage error (including a missing ``--packs`` outside a source checkout).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

from verigate.engine import Oracle
from verigate.expr import SpecError
from verigate.probes import baseline_plans, boundary_suite, probe_catalog
from verigate.spec import load_pack


def _jsonl(path: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def _dump(obj: Any) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def cmd_validate(a: argparse.Namespace) -> int:
    try:
        pack = load_pack(a.pack)
    except (SpecError, OSError, json.JSONDecodeError) as exc:
        _dump({"valid": False, "error": str(exc)})
        return 1
    _dump({"valid": True, "pack_id": pack.pack_id, "version": pack.version, "sha256": pack.sha256, "rules": len(pack.rules), "checks": len(pack.checks()), "layers": pack.layers})
    return 0


def cmd_derive(a: argparse.Namespace) -> int:
    pack = load_pack(a.pack)
    cases = boundary_suite(pack)
    out = Path(a.out) if a.out else None
    text = "".join(json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n" for c in cases)
    if out:
        out.write_text(text, encoding="utf-8")
        _dump({"cases": len(cases), "out": str(out)})
    else:
        sys.stdout.write(text)
    return 0


def cmd_catalog(a: argparse.Namespace) -> int:
    catalog = probe_catalog(load_pack(a.pack))
    _dump({**catalog, "baseline_plans": baseline_plans(catalog)} if a.baseline else catalog)
    return 0


def cmd_judge(a: argparse.Namespace) -> int:
    """Judge observations recorded by any test runner: one JSON object per line, ``{"case_id", "observation"}``."""
    pack = load_pack(a.pack)
    golden = json.loads(Path(a.golden).read_text()) if a.golden else None
    settings = json.loads(a.settings) if a.settings else None
    oracle = Oracle(pack, golden, settings)
    cases = {c.get("case_id") or c["template_id"]: {**c, "case_id": c.get("case_id") or c["template_id"]} for c in _jsonl(a.cases)}
    verdicts = []
    for rec in _jsonl(a.observations):
        case = cases.get(rec["case_id"])
        if case is None:
            verdicts.append({"case_id": rec["case_id"], "qualification": "Incomplete", "layers": {}, "note": "no such case"})
            continue
        verdicts.append(oracle.evaluate(case, rec["observation"]))
    missing = sorted(set(cases) - {v["case_id"] for v in verdicts})
    summary = Counter(v["qualification"] for v in verdicts)
    if missing:
        summary["Incomplete"] += len(missing)
    if a.out:
        Path(a.out).write_text("".join(json.dumps(v, ensure_ascii=False) + "\n" for v in verdicts), encoding="utf-8")
    _dump({"pack": pack.pack_id, "rule_version": pack.version, "summary": dict(summary), "not_observed": missing})
    return 0 if set(summary) <= {"Passed"} else 1


def cmd_fetch_schema(a: argparse.Namespace) -> int:
    """Downloads a pack's pinned schema (for schemas that may not be redistributed) and verifies its SHA-256."""
    pack = load_pack(a.pack)
    schema = pack.data["output"].get("schema") or {}
    if "url" not in schema:
        _dump({"fetched": False, "reason": "pack declares no schema URL"})
        return 1
    target = (pack.base_dir / schema["path"]).resolve()
    if not target.is_relative_to(pack.base_dir.resolve()):
        _dump({"fetched": False, "reason": "schema path escapes the pack directory"})
        return 1
    if not schema["url"].startswith("https://"):
        _dump({"fetched": False, "reason": "only https URLs are allowed"})
        return 1
    with urllib.request.urlopen(schema["url"], timeout=60) as resp:  # noqa: S310 - https only, digest-pinned
        data = resp.read()
    if hashlib.sha256(data).hexdigest() != schema["sha256"]:
        _dump({"fetched": False, "reason": "digest mismatch"})
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    _dump({"fetched": True, "path": str(target)})
    return 0


def _packs_dir(a: argparse.Namespace) -> Path:
    from verigate.examples.demo import default_packs_dir

    found = Path(a.packs) if a.packs else default_packs_dir()
    if found is None or not found.is_dir():
        sys.stderr.write("verigate: bundled packs not found; pass --packs DIR (the directory that contains orders_edi/ and api_v2/)\n")
        raise SystemExit(2)
    return found


def cmd_demo(a: argparse.Namespace) -> int:
    from verigate.examples.demo import run_api_demo, run_demo

    run = run_api_demo if a.domain == "api" else run_demo
    _dump(run(_packs_dir(a), mutation=a.mutation))
    return 0


def cmd_simulate(a: argparse.Namespace) -> int:
    """Runs a bundled example system on recorded cases and writes observations: a stand-in for your own test runner."""
    from verigate.examples import api_upgrade, orders

    settings = json.loads(a.settings) if a.settings else {}
    cases = _jsonl(a.cases)
    lines = []
    for c in cases:
        case = {**c, "case_id": c.get("case_id") or c["template_id"]}
        obs = api_upgrade.execute_case(case, a.build, settings) if a.domain == "api" else orders.execute_case(case, a.build)
        lines.append(json.dumps({"case_id": case["case_id"], "observation": obs}, ensure_ascii=False) + "\n")
    Path(a.out).write_text("".join(lines), encoding="utf-8")
    _dump({"domain": a.domain, "build": a.build, "settings": settings, "observations": len(lines), "out": a.out})
    return 0


def cmd_leaves(a: argparse.Namespace) -> int:
    """Output-leaf sensitivity for one accepted case: which produced fields could change without any rule noticing?"""
    from verigate.mutation import leaf_sensitivity

    pack = load_pack(a.pack)
    golden = json.loads(Path(a.golden).read_text()) if a.golden else None
    oracle = Oracle(pack, golden, json.loads(a.settings) if a.settings else None)
    cases = {c.get("case_id") or c["template_id"]: {**c, "case_id": c.get("case_id") or c["template_id"]} for c in _jsonl(a.cases)}
    observations = {r["case_id"]: r["observation"] for r in _jsonl(a.observations)}
    if a.case_id not in cases or a.case_id not in observations:
        _dump({"error": f"case {a.case_id!r} needs both a case and an observation"})
        return 2
    obs, keys = observations[a.case_id], pack.observation
    outcomes = obs.get(keys["outcomes"]) or []
    if len(outcomes) != 1 or not outcomes[0].get(keys["accepted"]):
        _dump({"error": "leaf sensitivity needs an accepted single-step case"})
        return 2
    report = leaf_sensitivity(oracle, cases[a.case_id], obs, keys["output"], pack.data["output"]["format"], outcomes_key=keys["outcomes"])
    _dump({"pack": pack.pack_id, "case_id": a.case_id, **report})
    return 0


def cmd_functions(a: argparse.Namespace) -> int:
    """The closed function registry that pack expressions may call."""
    import inspect

    from verigate.expr import FUNCTIONS, OPERATORS

    out = {}
    for name, fn in FUNCTIONS.items():
        try:
            out[name] = "(" + ", ".join(inspect.signature(fn).parameters) + ")"
        except (TypeError, ValueError):
            out[name] = "(...)"
    _dump({"operators": list(OPERATORS), "functions": out})
    return 0


def cmd_evaluate(a: argparse.Namespace) -> int:
    from verigate.examples.evaluate import evaluate

    files = evaluate(_packs_dir(a), a.only)
    target = Path(a.check or a.out)
    if a.check:
        stale = [name for name, text in files.items() if not (target / name).is_file() or (target / name).read_text(encoding="utf-8") != text]
        _dump({"checked": sorted(files), "stale": stale})
        return 1 if stale else 0
    target.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (target / name).write_text(text, encoding="utf-8")
    _dump({"written": sorted(files), "out": str(target)})
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="verigate", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("validate", help="validate a domain pack")
    s.add_argument("pack")
    s.set_defaults(fn=cmd_validate)
    s = sub.add_parser("derive", help="derive the boundary suite from the pack's input model")
    s.add_argument("pack")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_derive)
    s = sub.add_parser("catalog", help="derive the typed probe catalogue an agent may use")
    s.add_argument("pack")
    s.add_argument("--baseline", action="store_true", help="include the fixed no-AI sweep")
    s.set_defaults(fn=cmd_catalog)
    s = sub.add_parser("judge", help="judge recorded observations")
    s.add_argument("pack")
    s.add_argument("--cases", required=True)
    s.add_argument("--observations", required=True)
    s.add_argument("--golden")
    s.add_argument("--settings", help="JSON object overriding pack settings for one participant")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_judge)
    s = sub.add_parser("fetch-schema", help="download and verify a pinned schema that is not redistributed")
    s.add_argument("pack")
    s.set_defaults(fn=cmd_fetch_schema)
    s = sub.add_parser("leaves", help="output-leaf sensitivity: produced fields that no rule constrains")
    s.add_argument("pack")
    s.add_argument("--cases", required=True)
    s.add_argument("--observations", required=True)
    s.add_argument("--case-id", required=True)
    s.add_argument("--golden")
    s.add_argument("--settings", help="JSON object overriding pack settings for one participant")
    s.set_defaults(fn=cmd_leaves)
    s = sub.add_parser("functions", help="list the expression operators and functions a pack may use")
    s.set_defaults(fn=cmd_functions)
    packs_help = "directory with the bundled packs (default: <checkout>/packs)"
    s = sub.add_parser("demo", help="end-to-end demo on a bundled synthetic pack")
    s.add_argument("--domain", choices=["orders", "api"], default="orders")
    s.add_argument("--packs", help=packs_help)
    s.add_argument("--mutation", action="store_true", help="also run source mutation (about a minute)")
    s.set_defaults(fn=cmd_demo)
    s = sub.add_parser("simulate", help="run a bundled example system on cases and record observations (stand-in for your runner)")
    s.add_argument("domain", choices=["orders", "api"])
    s.add_argument("--build", required=True, help="orders: ord-1.0 | ord-0.9; api: v2-1.0 | v2-0.9")
    s.add_argument("--cases", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--settings", help="api only: JSON participant configuration of the example system, e.g. name_order")
    s.set_defaults(fn=cmd_simulate)
    s = sub.add_parser("evaluate", help="regenerate this toolkit's own evidence (VG-*.json) or check it is current")
    s.add_argument("--packs", help=packs_help)
    target = s.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", help="write the evidence files into this directory")
    target.add_argument("--check", help="regenerate in memory and fail if the files in this directory differ")
    s.add_argument("--only", choices=["VG-DERIVED", "VG-MUTATION", "VG-PORTABILITY"])
    s.set_defaults(fn=cmd_evaluate)
    args = p.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
