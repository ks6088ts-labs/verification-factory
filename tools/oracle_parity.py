"""Oracle parity corpus: a canonical digest of every verdict the payments oracle produces on a fixed corpus.

The corpus covers both banks, every gateway build (correct, seeded-defect and hold-out builds), all twelve mutants, the
reference-only path (no golden catalogue), a missing-XSD path and the baseline probe plans. The digest was frozen from
the hand-written oracle before it was replaced by the declarative engine (ADR-I11); tests/test_oracle_parity.py fails if
any verdict, finding, note or ordering changes.

Run: uv run python tools/oracle_parity.py            # print the current digest
     uv run python tools/oracle_parity.py --write    # refresh tests/fixtures/oracle_parity.json (review the diff)
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "oracle_parity.json"

BUILDS = {"bank-a": ["gw-a-2.1", "gw-a-2.2", "gw-x-corr"], "bank-b": ["gw-b-1.3", "gw-b-1.4", "gw-b-1.3n", "gw-b-1.3a"]}
CORRECT = {"bank-a": "gw-a-2.1", "bank-b": "gw-b-1.4"}


def _canon(v: dict[str, Any]) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def corpus() -> dict[str, list[str]]:
    from factory.agents.probes import BASELINE_PLANS, build_probe_cases, load_catalog
    from factory.config import get_settings
    from factory.kit.suite import generate_suite
    from factory.oracle.engine import Oracle
    from factory.runtime import bank_profile
    from factory.sut.gateway import MUTANTS
    from factory.sut.runner import execute_case

    s = get_settings()
    groups: dict[str, list[str]] = {}
    for bank, builds in BUILDS.items():
        profile = bank_profile(bank)
        suite = generate_suite(s.kit_dir, profile)
        oracle = Oracle(s.kit_dir, s.golden_dir, bank)
        reference_only = Oracle(s.kit_dir, None, bank)
        for build in builds:
            groups[f"{bank}/{build}"] = [_canon(oracle.evaluate(c, execute_case(c, build))) for c in suite]
        for m in MUTANTS:
            groups[f"{bank}/{CORRECT[bank]}+{m}"] = [_canon(oracle.evaluate(c, execute_case(c, CORRECT[bank], mutant=m))) for c in suite]
        groups[f"{bank}/reference-only/{builds[0]}"] = [_canon(reference_only.evaluate(c, execute_case(c, builds[0]))) for c in suite]
        catalog = load_catalog(s.kit_dir)
        probes = [p for plan in BASELINE_PLANS for p in plan]
        probes += [
            {"probe_id": "text_length", "params": {"field": f, "length": n, "charset": cs}}
            for f in ("remittance", "creditor_name", "debtor_name", "address")
            for n in (24, 70, 141, 300)
            for cs in ("ascii", "halfwidth-kana", "fullwidth-kana", "latin-accented")
        ]
        probes += [{"probe_id": "identifier_edge", "params": {"field": "e2e_ref", "length": n}} for n in (30, 31, 34)]
        probes += [{"probe_id": "response_pattern", "params": {"variant": "shared_e2e_triple"}}]
        for build in builds:
            out = []
            for seq, p in enumerate(probes, start=1):
                for c in build_probe_cases(p, catalog, profile, seq):
                    out.append(_canon(oracle.evaluate(c, execute_case(c, build))))
            groups[f"{bank}/probes/{build}"] = out
    groups["bank-a/edge"] = _edge_cases(Oracle(s.kit_dir, s.golden_dir, "bank-a"), generate_suite(s.kit_dir, bank_profile("bank-a")), execute_case)
    with tempfile.TemporaryDirectory() as tmp:
        kit = Path(tmp) / "kit"
        shutil.copytree(s.kit_dir, kit, ignore=shutil.ignore_patterns("*.xsd"))
        oracle = Oracle(kit, s.golden_dir, "bank-a")
        suite = generate_suite(s.kit_dir, bank_profile("bank-a"))
        groups["bank-a/missing-xsd"] = [_canon(oracle.evaluate(c, execute_case(c, "gw-a-2.1"))) for c in suite]
    return groups


def _edge_cases(oracle: Any, suite: list[dict[str, Any]], execute_case: Any) -> list[str]:
    """Malformed observations and inputs: every error path must keep producing the same verdict."""
    import copy

    out = []
    accept = next(c for c in suite if c["template_id"] == "C001")
    replay = next(c for c in suite if c["template_id"] == "C131")
    good = execute_case(accept, "gw-a-2.1")
    xml = good["outcomes"][0]["pacs008_xml"]

    def with_xml(text: str | None, accepted: bool = True) -> dict[str, Any]:
        obs = copy.deepcopy(good)
        obs["outcomes"][0].update(accepted=accepted, pacs008_xml=text)
        return obs

    variants = [
        (accept, {**good, "outcomes": []}),
        (accept, with_xml("not xml")),
        (accept, with_xml('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')),
        (accept, with_xml(xml.replace("<NbOfTxs>1</NbOfTxs>", ""))),
        (accept, with_xml(xml.replace("<ChrgBr>SHAR</ChrgBr>", "<ChrgBr>DEBT</ChrgBr>"))),
        (accept, with_xml(None, accepted=False)),
        ({**accept, "input": {k: v for k, v in accept["input"].items() if k != "uetr"}}, good),
        ({**accept, "template_id": "NO-GOLDEN"}, good),
        (replay, execute_case(replay, "gw-a-2.1", mutant="M10")),
    ]
    for case, obs in variants:
        out.append(_canon(oracle.evaluate(case, obs)))
    return out


def summarise(groups: dict[str, list[str]]) -> dict[str, Any]:
    per_group = {k: hashlib.sha256("\n".join(v).encode()).hexdigest() for k, v in sorted(groups.items())}
    total = hashlib.sha256("\n".join(f"{k}:{d}" for k, d in per_group.items()).encode()).hexdigest()
    return {"verdicts": sum(len(v) for v in groups.values()), "groups": len(groups), "sha256": total, "per_group": per_group}


def main() -> None:
    summary = summarise(corpus())
    if "--write" in sys.argv:
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: summary[k] for k in ("verdicts", "groups", "sha256")}))


if __name__ == "__main__":
    main()
