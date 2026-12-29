"""Domain-pack specification: loading and strict validation.

A pack is a directory with ``pack.json`` (and optional pinned schema files). It declares the rules, the reference model
(``derive``), rejection codes, staged checks per layer, replay expectations and, optionally, an input model used to derive
boundary cases and agent probes. Validation runs at load time so that a malformed pack is a configuration error, never a
verdict. Every check must cite a declared rule, so every finding traces back to a reviewed rule text.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from verigate.expr import SpecError, validate

SCHEMA = "verigate.pack/v1"

CHECK_TYPES: dict[str, tuple[set[str], set[str]]] = {
    # type: (required keys, optional keys) besides type/rule_id/layer/when
    "present": ({"fields"}, set()),
    "all_equal": ({"pairs", "field", "kind"}, set()),
    "equals": ({"expected", "actual", "field"}, {"kind", "render"}),
    "decimal_places": ({"value", "places", "field"}, {"kind"}),
    "no_control_chars": (set(), {"kind"}),
    "max_count": ({"values", "max", "field"}, {"kind", "report"}),
    "decimal_equals": ({"amount", "currency", "expected_amount", "expected_currency", "field"}, {"kind"}),
    "preserved": ({"expected", "actual", "field"}, {"stuffing"}),
}
TOP_LEVEL = {
    "schema",
    "pack_id",
    "profile_id",
    "version",
    "status",
    "description",
    "settings",
    "rules",
    "layers",
    "observation",
    "output",
    "expectation",
    "derive",
    "stages",
    "replay",
    "inputs",
}
OBSERVATION_DEFAULTS = {"outcomes": "outcomes", "accepted": "accepted", "reason": "reject_reason", "output": "output"}
FIELD_TYPES: dict[str, set[str]] = {
    "text": {"max_len"},
    "int": {"min", "max"},
    "digits": {"len"},
    "pattern": {"valid", "invalid"},
    "enum": {"values"},
    "date": {"valid", "invalid"},
    "list": {"max_items"},
}


@dataclass(frozen=True)
class Pack:
    data: dict[str, Any]
    base_dir: Path

    @property
    def pack_id(self) -> str:
        return str(self.data["pack_id"])

    @property
    def version(self) -> str:
        return str(self.data["version"])

    @property
    def rules(self) -> list[dict[str, Any]]:
        return list(self.data["rules"])

    @property
    def rule_ids(self) -> set[str]:
        return {r["rule_id"] for r in self.data["rules"]}

    @property
    def layers(self) -> list[str]:
        return list(self.data["layers"])

    @property
    def settings(self) -> dict[str, Any]:
        return dict(self.data.get("settings", {}))

    @property
    def observation(self) -> dict[str, str]:
        return {**OBSERVATION_DEFAULTS, **self.data.get("observation", {})}

    @property
    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(self.data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def checks(self) -> list[dict[str, Any]]:
        return [c for stage in self.data.get("stages", []) for c in stage["checks"]]


def _fail(where: str, msg: str) -> SpecError:
    return SpecError(f"{where}: {msg}")


def _require(obj: dict[str, Any], keys: set[str], where: str) -> None:
    missing = keys - set(obj)
    if missing:
        raise _fail(where, f"missing {sorted(missing)}")


def _validate_check(c: dict[str, Any], where: str, layers: set[str], rules: set[str]) -> None:
    t = c.get("type")
    if t not in CHECK_TYPES:
        raise _fail(where, f"unknown check type {t!r}")
    required, optional = CHECK_TYPES[t]
    _require(c, required | {"rule_id", "layer"}, where)
    extra = set(c) - required - optional - {"type", "rule_id", "layer", "when"}
    if extra:
        raise _fail(where, f"unknown keys {sorted(extra)}")
    if c["layer"] not in layers:
        raise _fail(where, f"undeclared layer {c['layer']!r}")
    if c["rule_id"] not in rules:
        raise _fail(where, f"undeclared rule {c['rule_id']!r}")
    if c.get("render", "short") not in ("short", "raw"):
        raise _fail(where, "render must be short or raw")
    for k in required | optional | {"when"}:
        if k in c and k not in ("field", "kind", "render", "report", "stuffing"):
            node = c[k]
            if k == "fields":
                for e in node.values():
                    validate(e)
            elif k == "pairs":
                for a, b in node:
                    validate(a)
                    validate(b)
            else:
                validate(node)
    if "stuffing" in c:
        s = c["stuffing"]
        _require(s, {"rule_id", "min_len", "exclude"}, where + ".stuffing")
        if s["rule_id"] not in rules:
            raise _fail(where, f"undeclared rule {s['rule_id']!r}")


def validate_pack(data: dict[str, Any]) -> None:
    if data.get("schema", SCHEMA) != SCHEMA:
        raise SpecError(f"unsupported pack schema {data.get('schema')!r}")
    extra = {k for k in set(data) - TOP_LEVEL if not k.startswith("x-")}
    if extra:
        raise SpecError(f"unknown top-level keys {sorted(extra)}")
    _require(data, {"pack_id", "version", "rules", "layers", "output", "expectation"}, "pack")
    layers = set(data["layers"])
    if len(layers) != len(data["layers"]):
        raise SpecError("duplicate layer names")
    seen: set[str] = set()
    for r in data["rules"]:
        _require(r, {"rule_id", "layer", "text"}, f"rule {r.get('rule_id')}")
        if r["rule_id"] in seen:
            raise SpecError(f"duplicate rule {r['rule_id']}")
        if r["layer"] not in layers:
            raise SpecError(f"rule {r['rule_id']}: undeclared layer {r['layer']!r}")
        seen.add(r["rule_id"])
    out = data["output"]
    _require(out, {"format"}, "output")
    if out["format"] not in ("xml", "json"):
        raise SpecError(f"unsupported output format {out['format']!r}")
    if "schema" in out:
        _require(out["schema"], {"layer", "rule_id"}, "output.schema")
        if out["schema"]["layer"] not in layers or out["schema"]["rule_id"] not in seen:
            raise SpecError("output.schema cites an undeclared layer or rule")
    exp = data["expectation"]
    _require(exp, {"layer", "rule_id", "reject_when"}, "expectation")
    if exp["layer"] not in layers or exp["rule_id"] not in seen:
        raise SpecError("expectation cites an undeclared layer or rule")
    for i, r in enumerate(exp["reject_when"]):
        _require(r, {"code", "when"}, f"expectation.reject_when[{i}]")
        validate(r["when"])
    if "idempotency" in exp:
        _require(exp["idempotency"], {"key", "conflict_code"}, "expectation.idempotency")
        validate(exp["idempotency"]["key"])
    for name, e in data.get("derive", {}).items():
        try:
            validate(e)
        except SpecError as exc:
            raise SpecError(f"derive.{name}: {exc}") from exc
    for si, stage in enumerate(data.get("stages", [])):
        _require(stage, {"name", "checks"}, f"stages[{si}]")
        for ci, c in enumerate(stage["checks"]):
            _validate_check(c, f"stages[{si}].checks[{ci}]", layers, seen)
    if "replay" in data:
        rp = data["replay"]
        _require(rp, {"layer", "ledger", "statuses", "final_status", "settled_twice_rule", "uncorrelated_rule", "final_status_rule"}, "replay")
        cited = {rp["settled_twice_rule"], rp["uncorrelated_rule"], rp["final_status_rule"], *rp.get("intermediate", {}).values()}
        if rp["layer"] not in layers or not cited <= seen:
            raise SpecError("replay cites an undeclared layer or rule")
    if "inputs" in data:
        model = data["inputs"]
        _require(model, {"base", "fields"}, "inputs")
        for name, f in model["fields"].items():
            if f.get("type") not in FIELD_TYPES:
                raise SpecError(f"inputs.fields.{name}: unknown type {f.get('type')!r}")
            _require(f, FIELD_TYPES[f["type"]], f"inputs.fields.{name}")
            if not set(f.get("rules", [])) <= seen:
                raise SpecError(f"inputs.fields.{name}: undeclared rule")


def load_pack(path: str | Path) -> Pack:
    p = Path(path)
    file = p / "pack.json" if p.is_dir() else p
    data = json.loads(file.read_text(encoding="utf-8"))
    validate_pack(data)
    return Pack(data, file.parent)
