"""Suite generation (US-05): one kit, many bank profiles. Common vs bank-specific cases stay distinguishable."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from factory.contracts import BankProfile

MAX_CASES_PER_RUN = 1000


def load_templates(kit_dir: Path) -> list[dict[str, Any]]:
    with (kit_dir / "cases" / "templates.jsonl").open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _subst(obj: Any, mapping: dict[str, str]) -> Any:
    if isinstance(obj, str):
        return mapping.get(obj, obj)
    if isinstance(obj, list):
        return [_subst(x, mapping) for x in obj]
    if isinstance(obj, dict):
        return {k: _subst(v, mapping) for k, v in obj.items()}
    return obj


def instantiate(template: dict[str, Any], profile: BankProfile, case_id: str | None = None) -> dict[str, Any]:
    mapping = {"$SELF_BIC": profile.bic, "$PEER_BIC": profile.peer_bic}
    case = _subst(copy.deepcopy(template), mapping)
    prefix = "".join(p[0] for p in profile.bank_id.split("-")).upper()
    case["case_id"] = case_id or f"{prefix}-{template['template_id']}"
    case["bank_id"] = profile.bank_id
    case["mandatory"] = True
    return case


def generate_suite(kit_dir: Path, profile: BankProfile) -> list[dict[str, Any]]:
    suite = []
    for t in load_templates(kit_dir):
        if t["scope"] == "common" or profile.bank_id in t.get("applies_to", []):
            suite.append(instantiate(t, profile))
    if len(suite) > MAX_CASES_PER_RUN:
        raise ValueError("suite exceeds per-run limit")
    return suite


def validate_generated_case(case: dict[str, Any], known_rules: set[str]) -> str | None:
    """US-05 AC3: malformed or rule-less candidate cases are rejected, never executed as code."""
    if not isinstance(case, dict):
        return "not_an_object"
    if not case.get("rule_ids") or not set(case["rule_ids"]) <= known_rules:
        return "unknown_or_missing_rule"
    if case.get("kind") not in ("convert", "replay"):
        return "bad_kind"
    if case["kind"] == "convert" and not isinstance(case.get("input"), dict):
        return "missing_input"
    return None
