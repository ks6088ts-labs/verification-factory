"""Spec-derived test design: boundary cases, a typed probe catalogue for agents, probe sessions and claim verification.

A pack may declare an input model (``inputs``): a valid base input and typed fields (text, int, digits, pattern, enum,
date, list). From it this module derives, without any hand-written expectations:

- a boundary suite (classic boundary-value analysis per field: limits, limits +/- 1, charsets, leading zeros, ...);
- a probe catalogue: the only actions an exploring agent may request, with bounded parameters.

Expectations for derived cases come from the pack's reference model; no golden entry exists for them. An agent's defect
claim is accepted as Verified only if a cited case actually failed on the cited rule in an oracle verdict.
"""

from __future__ import annotations

import copy
import json
import random
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any

from verigate.spec import Pack

CHARSETS = {
    "ascii": "ABCDEFGHJKLMNPQRSTUVWXYZ",
    "halfwidth-kana": "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜ",
    "fullwidth-kana": "アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワ",
    "latin-accented": "ÁÉÍÓÚÀÈÌÒÙÂÊÎÔÛÄËÏÖÜÇÑ",
}
MAX_PROBES_PER_PLAN = 12
VERIFIED, UNVERIFIED = "Verified", "Unverified"


class ProbeError(ValueError):
    pass


# ---------------------------------------------------------------------- input model helpers


def _set(obj: dict[str, Any], path: str, value: Any) -> None:
    """Sets a dotted path; ``lines[].qty`` addresses the first element of ``lines``."""
    parts = path.split(".")
    cur: Any = obj
    for part in parts[:-1]:
        cur = cur[part[:-2]][0] if part.endswith("[]") else cur[part]
    last = parts[-1]
    if last.endswith("[]"):
        cur[last[:-2]][0] = value
    else:
        cur[last] = value


def _text(charset: str, length: int, rng: random.Random) -> str:
    alphabet = CHARSETS[charset]
    return "".join(rng.choice(alphabet) for _ in range(length))


def _field_values(name: str, f: dict[str, Any], base_item: Any, rng: random.Random) -> list[tuple[str, Any]]:
    """Boundary values for one field as (label, value). Labels are stable so suites are reproducible."""
    t = f["type"]
    out: list[tuple[str, Any]] = []
    if t == "text":
        lo, hi = f.get("min_len", 0), f["max_len"]
        for cs in f.get("charsets", ["ascii"]):
            for n in sorted({lo, max(lo, 1), hi, hi + 1}):
                out.append((f"{cs} len={n}", _text(cs, n, rng)))
        if lo > 0:
            out.append(("blank", " " * lo))
        out.append(("control character", "A\u0007B"))
    elif t == "int":
        lo, hi = f["min"], f["max"]
        out += [("min", lo), ("min-1", lo - 1), ("max", hi), ("max+1", hi + 1), ("zero", 0)]
    elif t == "digits":
        n = f["len"]
        out += [
            ("all zeros", "0" * n),
            ("leading zero", "0" + "1" * (n - 1)),
            ("all nines", "9" * n),
            (f"len={n - 1}", "1" * (n - 1)),
            (f"len={n + 1}", "1" * (n + 1)),
            ("non-digit", "1" * (n - 1) + "A"),
        ]
    elif t == "pattern":
        out += [(f"valid {v}", v) for v in f.get("valid", [])] + [(f"invalid {v}", v) for v in f.get("invalid", [])]
    elif t == "enum":
        out += [(f"value {v}", v) for v in f["values"]] + [(f"invalid {v}", v) for v in f.get("invalid", [])]
    elif t == "date":
        out += [(f"valid {v}", v) for v in f.get("valid", [])] + [(f"invalid {v}", v) for v in f.get("invalid", [])]
    elif t == "list":
        lo, hi = f.get("min_items", 0), f["max_items"]
        for n in sorted({lo, max(lo - 1, 0), 1, hi, hi + 1}):
            out.append((f"items={n}", [_list_item(base_item, i) for i in range(n)]))
    else:
        raise ProbeError(f"unknown field type {t!r} for {name}")
    return out


def _list_item(base_item: Any, i: int) -> Any:
    """Repeating-group elements are copies of the base element: valid by construction, varied only in count."""
    return copy.deepcopy(base_item)


def _list_base_item(model: dict[str, Any], path: str) -> Any:
    from verigate.expr import resolve_path

    v = resolve_path(model["base"], path)
    return v[0] if isinstance(v, list) and v else {}


def boundary_suite(pack: Pack, seed: int = 11) -> list[dict[str, Any]]:
    """Derived suite: one case per (field, boundary value), plus the unmodified base input."""
    model = pack.data.get("inputs")
    if not model:
        return []
    rng = random.Random(seed)
    cases = [{"case_id": "D-0000", "kind": "convert", "intent": "base input", "field": None, "rule_ids": [], "input": copy.deepcopy(model["base"])}]
    for name, f in model["fields"].items():
        base_item = _list_base_item(model, name) if f["type"] == "list" else None
        for label, value in _field_values(name, f, base_item, rng):
            inp = copy.deepcopy(model["base"])
            _set(inp, name, value)
            cases.append({"case_id": f"D-{len(cases):04d}", "kind": "convert", "intent": f"boundary {name}: {label}", "field": name, "rule_ids": list(f.get("rules", [])), "input": inp})
    return cases


# ---------------------------------------------------------------------- probe catalogue


def probe_catalog(pack: Pack) -> dict[str, Any]:
    """The typed actions an exploring agent may request. Derived from the input model; agents cannot add code."""
    model = pack.data.get("inputs") or {}
    fields = model.get("fields", {})
    probes = []
    by_type: dict[str, list[str]] = defaultdict(list)
    for name, f in fields.items():
        by_type[f["type"]].append(name)
    if by_type["text"]:
        probes.append(
            {
                "probe_id": "text_length",
                "params": {"field": by_type["text"], "length": {"min": 0, "max": max(fields[n]["max_len"] for n in by_type["text"]) + 50}, "charset": sorted(CHARSETS)},
                "purpose": "bound truncation and loss by field, length and character set",
            }
        )
    if by_type["int"]:
        probes.append({"probe_id": "int_value", "params": {"field": by_type["int"], "kind": ["min", "min-1", "max", "max+1", "zero"]}, "purpose": "numeric limits"})
    if by_type["digits"]:
        probes.append(
            {
                "probe_id": "digits_value",
                "params": {"field": by_type["digits"], "kind": ["all zeros", "leading zero", "all nines", "short", "long", "non-digit"]},
                "purpose": "digit strings that look numeric",
            }
        )
    if by_type["enum"]:
        probes.append(
            {
                "probe_id": "enum_value",
                "params": {"field": by_type["enum"], "value": sorted({str(v) for n in by_type["enum"] for v in fields[n]["values"] + fields[n].get("invalid", [])})},
                "purpose": "code lists",
            }
        )
    if by_type["list"]:
        probes.append(
            {
                "probe_id": "list_length",
                "params": {"field": by_type["list"], "length": {"min": 0, "max": max(fields[n]["max_items"] for n in by_type["list"]) + 5}},
                "purpose": "repeating groups, paging and totals",
            }
        )
    if pack.data["expectation"].get("idempotency"):
        probes.append({"probe_id": "resend", "params": {"variant": ["identical", "changed"]}, "purpose": "idempotency and conflict detection"})
    scenarios = (pack.data.get("replay") or {}).get("scenarios", [])
    if scenarios:
        probes.append({"probe_id": "response_pattern", "params": {"variant": list(scenarios)}, "purpose": "status correlation and monotonic state"})
    for p in probes:
        p["rule_ids"] = sorted({r for name in _param_fields(p) for r in fields.get(name, {}).get("rules", [])})
    return {"pack_id": pack.pack_id, "pack_version": pack.version, "max_probes_per_plan": MAX_PROBES_PER_PLAN, "probes": probes}


def _param_fields(p: dict[str, Any]) -> list[str]:
    f = p["params"].get("field")
    return f if isinstance(f, list) else []


def _choice(value: Any, allowed: list[Any], name: str) -> Any:
    if value not in allowed:
        raise ProbeError(f"{name} must be one of {allowed}")
    return value


def _clamp(value: Any, spec: dict[str, int], name: str) -> int:
    try:
        v = int(value)
    except (TypeError, ValueError) as exc:
        raise ProbeError(f"{name} must be an integer") from exc
    if not spec["min"] <= v <= spec["max"]:
        raise ProbeError(f"{name} out of range {spec['min']}..{spec['max']}")
    return v


def build_probe_case(pack: Pack, catalog: dict[str, Any], probe: dict[str, Any], seq: int, seed: int = 7) -> dict[str, Any]:
    """Validates a probe request against the catalogue and returns one concrete case. Never executes code."""
    spec = next((p for p in catalog["probes"] if p["probe_id"] == probe.get("probe_id")), None)
    if spec is None:
        raise ProbeError("unknown probe_id")
    model = pack.data["inputs"]
    params = probe.get("params", {}) or {}
    ps = spec["params"]
    rng = random.Random(seed * 100_003 + seq)
    inp = copy.deepcopy(model["base"])
    case: dict[str, Any] = {"case_id": f"PRB-{seq:04d}", "probe_id": spec["probe_id"], "params": params, "rule_ids": spec["rule_ids"], "intent": spec["purpose"], "kind": "convert"}
    pid = spec["probe_id"]
    if pid in ("text_length", "int_value", "digits_value", "enum_value", "list_length"):
        field = _choice(params.get("field"), ps["field"], "field")
        f = model["fields"][field]
        if pid == "text_length":
            value: Any = _text(_choice(params.get("charset", "ascii"), ps["charset"], "charset"), _clamp(params.get("length"), ps["length"], "length"), rng)
        elif pid == "int_value":
            kind = _choice(params.get("kind"), ps["kind"], "kind")
            value = {"min": f["min"], "min-1": f["min"] - 1, "max": f["max"], "max+1": f["max"] + 1, "zero": 0}[kind]
        elif pid == "digits_value":
            kind, n = _choice(params.get("kind"), ps["kind"], "kind"), f["len"]
            value = {"all zeros": "0" * n, "leading zero": "0" + "1" * (n - 1), "all nines": "9" * n, "short": "1" * (n - 1), "long": "1" * (n + 1), "non-digit": "1" * (n - 1) + "A"}[kind]
        elif pid == "enum_value":
            value = _choice(params.get("value"), ps["value"], "value")
        else:
            base_item = _list_base_item(model, field)
            value = [_list_item(base_item, i) for i in range(_clamp(params.get("length"), ps["length"], "length"))]
        _set(inp, field, value)
        case["input"] = inp
    elif pid == "resend":
        variant = _choice(params.get("variant"), ps["variant"], "variant")
        changed = copy.deepcopy(inp)
        if variant == "changed":
            from verigate.expr import resolve_path

            target = model.get("resend_change") or next(n for n, f in model["fields"].items() if f["type"] in ("int", "text"))
            current = resolve_path(changed, target.replace("[]", ".0"))
            _set(changed, target, current + 1 if isinstance(current, int) else f"{current}X")
        case.update(kind="replay", inputs={"A": inp, "B": changed}, steps=[{"send": "A"}, {"send": "B"}])
    elif pid == "response_pattern":
        variant = _choice(params.get("variant"), ps["variant"], "variant")
        case.update(kind="replay", inputs={"A": inp}, steps=[{"send": "A"}], scenario={variant: True})
    else:  # pragma: no cover - catalogue and builder out of sync
        raise ProbeError("probe not implemented")
    return case


def baseline_plans(catalog: dict[str, Any]) -> list[list[dict[str, Any]]]:
    """A fixed, failure-independent sweep with the same plan limit an agent has (the no-AI comparison)."""
    probes: list[dict[str, Any]] = []
    for p in catalog["probes"]:
        ps = p["params"]
        if p["probe_id"] == "text_length":
            for f in ps["field"]:
                for cs in ps["charset"]:
                    probes.append({"probe_id": "text_length", "params": {"field": f, "length": ps["length"]["max"] - 50, "charset": cs}})
        elif p["probe_id"] in ("int_value", "digits_value"):
            probes += [{"probe_id": p["probe_id"], "params": {"field": f, "kind": k}} for f in ps["field"] for k in ps["kind"]]
        elif p["probe_id"] == "enum_value":
            probes += [{"probe_id": "enum_value", "params": {"field": f, "value": v}} for f in ps["field"] for v in ps["value"]]
        elif p["probe_id"] == "list_length":
            probes += [{"probe_id": "list_length", "params": {"field": f, "length": n}} for f in ps["field"] for n in (1, ps["length"]["max"] - 5)]
        else:
            probes += [{"probe_id": p["probe_id"], "params": {"variant": v}} for v in ps["variant"]]
    return [probes[i : i + MAX_PROBES_PER_PLAN] for i in range(0, len(probes), MAX_PROBES_PER_PLAN)]


# ---------------------------------------------------------------------- sessions and claims


Executor = Callable[[dict[str, Any]], dict[str, Any]]


class ProbeSession:
    """Runs agent-chosen plans: catalogue validation, all-or-nothing plan limit, execution, independent judgement."""

    def __init__(self, pack: Pack, oracle: Any, execute: Executor, catalog: dict[str, Any] | None = None, max_plans: int = 5) -> None:
        self.pack = pack
        self.oracle = oracle
        self.execute = execute
        self.catalog = catalog or probe_catalog(pack)
        self.max_plans = max_plans
        self.plans: list[dict[str, Any]] = []
        self.results: list[dict[str, Any]] = []
        self.rejected: list[dict[str, Any]] = []
        self.seen: Counter[str] = Counter()
        self._seq = 0

    def run_plan(self, probes: list[dict[str, Any]], rationale: str) -> list[dict[str, Any]]:
        if len(self.plans) >= self.max_plans:
            self.rejected.append({"reason": "PlanBudgetExhausted"})
            return [{"rejected": "PlanBudgetExhausted", "executed": 0}]
        self.plans.append({"probes": probes, "rationale": rationale[:300]})
        if len(probes) > self.catalog["max_probes_per_plan"]:
            # An over-limit plan is refused whole: never truncated and partly executed. It still used a plan.
            self.rejected.append({"reason": "LimitExceeded", "count": len(probes)})
            return [{"rejected": "LimitExceeded", "requested": len(probes), "max": self.catalog["max_probes_per_plan"], "executed": 0}]
        out: list[dict[str, Any]] = []
        for p in probes:
            self.seen[json.dumps(p, sort_keys=True)] += 1
            self._seq += 1
            try:
                case = build_probe_case(self.pack, self.catalog, p, self._seq)
            except ProbeError as exc:
                self.rejected.append({"probe": p, "reason": str(exc)})
                out.append({"probe": p, "rejected": str(exc)})
                continue
            verdict = self.oracle.evaluate(case, self.execute(case))
            findings = [{k: f[k] for k in ("rule_id", "field", "kind", "expected", "actual") if k in f} for lr in verdict["layers"].values() for f in lr["findings"]]
            r = {"case_id": case["case_id"], "probe_id": case["probe_id"], "params": case["params"], "qualification": verdict["qualification"], "findings": findings[:6]}
            self.results.append(r)
            out.append(r)
        return out

    @property
    def duplicate_rate(self) -> float:
        total = sum(self.seen.values())
        return round((total - len(self.seen)) / total, 3) if total else 0.0

    def untested(self) -> list[str]:
        explored = {r["probe_id"] for r in self.results}
        return [f"probe family not exercised: {p['probe_id']}" for p in self.catalog["probes"] if p["probe_id"] not in explored]


def verify_claims(claims: list[dict[str, Any]], results: list[dict[str, Any]], verdicts: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """A claim {rule_id, evidence_case_ids} is Verified only if a cited case failed on that rule in an oracle verdict."""
    index: dict[str, set[str]] = {}
    for r in results:
        index[r["case_id"]] = {f["rule_id"] for f in r["findings"]} if r.get("qualification") == "Failed" else set()
    for v in verdicts or []:
        if v["qualification"] == "Failed":
            index[v["case_id"]] = {f["rule_id"] for lr in v["layers"].values() for f in lr["findings"]}
    out = []
    for d in claims:
        cited = [cid for cid in d.get("evidence_case_ids", []) if d.get("rule_id") in index.get(cid, set())]
        out.append({**d, "status": VERIFIED if cited else UNVERIFIED, "verified_evidence": cited})
    return out


def defect_signatures(results: list[dict[str, Any]], failure_groups: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Deterministic defect signatures (rule, field) from evidence, independent of what any agent claimed."""
    sig: dict[tuple[str, str], list[str]] = defaultdict(list)
    for g in failure_groups or []:
        if g["rule_id"] != "-":
            sig[(g["rule_id"], g["field"])].extend(g["example_case_ids"][:2])
    for r in results:
        if r.get("qualification") == "Failed":
            for f in r["findings"]:
                sig[(f["rule_id"], f["field"])].append(r["case_id"])
    return [{"rule_id": k[0], "field": k[1], "evidence_case_ids": v[:5]} for k, v in sig.items()]
