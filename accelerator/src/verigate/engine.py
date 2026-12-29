"""Declarative layered oracle. Judges observations of a system under test against a domain pack; never consults an LLM.

The engine is domain-neutral: a pack supplies the rules, the reference model and the checks; a format adapter supplies the
document model. Verdict semantics are fixed here and shared by every pack:

- each layer is Pass, Fail, Incomplete, Error or NotApplicable; Fail anywhere makes the case Failed;
- Incomplete or Error anywhere (missing schema, missing observation, oracle defect) makes it Incomplete, never Passed;
- a golden expectation, when present, overrides the reference model and any disagreement is recorded on the verdict.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from verigate.adapters import SchemaUnavailable, adapter_for
from verigate.expr import Context, evaluate, has_control
from verigate.spec import Pack

PASS, FAIL, INCOMPLETE, ERROR, NOT_APPLICABLE = "Pass", "Fail", "Incomplete", "Error", "NotApplicable"
PASSED, FAILED, QUAL_INCOMPLETE = "Passed", "Failed", "Incomplete"

SchemaProvider = Callable[[dict[str, Any]], tuple[Any | None, str | None]]


@dataclass
class Finding:
    rule_id: str
    layer: str
    field: str
    kind: str
    expected: str | None = None
    actual: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class LayerResult:
    outcome: str = NOT_APPLICABLE
    findings: list[Finding] = field(default_factory=list)
    note: str | None = None

    def fail(self, f: Finding) -> None:
        self.findings.append(f)
        self.outcome = FAIL

    def passed_if_clean(self) -> None:
        if self.outcome == NOT_APPLICABLE:
            self.outcome = PASS


def short(v: Any) -> str:
    s = str(v)
    return s if len(s) <= 80 else s[:77] + "..."


def _raw(v: Any) -> str | None:
    return None if v is None else str(v)


def qualify(outcomes: list[str]) -> str:
    if FAIL in outcomes:
        return FAILED
    if ERROR in outcomes or INCOMPLETE in outcomes:
        return QUAL_INCOMPLETE
    return PASSED


class Oracle:
    def __init__(
        self,
        pack: Pack,
        golden: dict[str, Any] | None = None,
        settings: dict[str, Any] | None = None,
        schema_provider: SchemaProvider | None = None,
    ) -> None:
        self.pack = pack
        self.spec = pack.data
        self.rule_version = pack.version
        self.golden = golden or {}
        self.params = {**pack.settings, **(settings or {})}
        self.adapter = adapter_for(self.spec["output"])
        self.obs_keys = pack.observation
        self._schema_provider = schema_provider or self._pack_schema

    # ------------------------------------------------------------------ public

    def evaluate(self, case: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]:
        layers = {name: LayerResult() for name in self.pack.layers}
        try:
            self._evaluate(case, observation, layers)
        except Exception as exc:  # oracle defect -> Error, never Pass
            for lr in layers.values():
                if lr.outcome == NOT_APPLICABLE:
                    lr.outcome = ERROR
                    lr.note = f"oracle error: {type(exc).__name__}"
        return {
            "case_id": case["case_id"],
            "rule_version": self.rule_version,
            "expectation_source": "golden" if self._golden_for(case) else "reference",
            "qualification": qualify([lr.outcome for lr in layers.values()]),
            "layers": {n: {"outcome": lr.outcome, "findings": [f.to_dict() for f in lr.findings], **({"note": lr.note} if lr.note else {})} for n, lr in layers.items()},
        }

    def expected_reject(self, inp: dict[str, Any]) -> str | None:
        """Reference model of rejection: the first matching rule in declared order wins."""
        ctx = Context(input=inp, params=self.params)
        for r in self.spec["expectation"]["reject_when"]:
            if evaluate(r["when"], ctx):
                return str(r["code"])
        return None

    def derived(self, inp: dict[str, Any]) -> dict[str, Any]:
        ctx = Context(input=inp, params=self.params)
        return {name: evaluate(e, ctx) for name, e in self.spec.get("derive", {}).items()}

    # ------------------------------------------------------------------ core

    def _golden_for(self, case: dict[str, Any]) -> dict[str, Any] | None:
        tid = case.get("template_id")
        return self.golden.get(tid) if tid else None

    def _evaluate(self, case: dict[str, Any], obs: dict[str, Any], layers: dict[str, LayerResult]) -> None:
        exp_spec = self.spec["expectation"]
        exp_layer = layers[exp_spec["layer"]]
        k = self.obs_keys
        inputs = case.get("inputs") or {"main": case["input"]}
        steps = case.get("steps") or [{"send": "main"}]
        outcomes = obs.get(k["outcomes"], [])
        if len(outcomes) != len(steps):
            exp_layer.outcome = INCOMPLETE
            exp_layer.note = "observation does not cover every step"
            return
        golden = self._golden_for(case)
        idem = exp_spec.get("idempotency")
        seen_content: dict[Any, str] = {}
        accepted_keys: list[Any] = []
        for i, (step, out) in enumerate(zip(steps, outcomes, strict=True)):
            inp = inputs[step["send"]]
            exp_reason = self.expected_reject(inp)
            key = evaluate(idem["key"], Context(input=inp, params=self.params)) if idem else None
            content = json.dumps(inp, sort_keys=True)
            if idem and exp_reason is None and key in seen_content:
                exp_reason = None if seen_content[key] == content else str(idem["conflict_code"])
            if golden is not None:
                g = golden["steps"][i]
                exp_accept, exp_reason_g = g["accepted"], g.get("reject_reason")
                if exp_accept != (exp_reason is None) or (not exp_accept and exp_reason_g != exp_reason):
                    # The golden catalogue is authoritative; a disagreement with the reference model is itself recorded.
                    exp_layer.note = "golden and reference model disagree; golden applied"
                exp_reason = None if exp_accept else exp_reason_g
            self._check_expectation(out, exp_reason, exp_layer, i)
            if idem:
                if exp_reason is None and key not in seen_content:
                    accepted_keys.append(key)
                seen_content.setdefault(key, content)
            produced = out.get(k["output"])
            if out.get(k["accepted"]) and produced and (i == 0 or step["send"] not in [s["send"] for s in steps[:i]]):
                self._check_output(produced, inp, layers)
        for name in self.pack.layers:
            if name not in (exp_spec["layer"], self.spec.get("replay", {}).get("layer")):
                layers[name].passed_if_clean()
        if "replay" in self.spec and (case.get("kind") == "replay" or len(steps) > 1):
            self._check_replay(obs, accepted_keys, layers[self.spec["replay"]["layer"]])
        exp_layer.passed_if_clean()

    def _check_expectation(self, out: dict[str, Any], exp_reason: str | None, lr: LayerResult, step: int) -> None:
        rule, layer = self.spec["expectation"]["rule_id"], self.spec["expectation"]["layer"]
        accepted, reason = out.get(self.obs_keys["accepted"]), out.get(self.obs_keys["reason"])
        if exp_reason is None and not accepted:
            lr.fail(Finding(rule, layer, f"step[{step}]", "unexpected_reject", "accepted", reason))
        elif exp_reason is not None and accepted:
            lr.fail(Finding(rule, layer, f"step[{step}]", "unexpected_accept", exp_reason, "accepted"))
        elif exp_reason is not None and reason != exp_reason:
            lr.fail(Finding(rule, layer, f"step[{step}]", "wrong_reason", exp_reason, reason))

    # ------------------------------------------------------------------ produced artefact

    def _pack_schema(self, schema: dict[str, Any]) -> tuple[Any | None, str | None]:
        if "path" not in schema or "sha256" not in schema:
            return None, "schema not bundled with the pack"
        base = self.pack.base_dir.resolve()
        if not (base / schema["path"]).resolve().is_relative_to(base):
            return None, "schema path escapes the pack directory"
        try:
            return self.adapter.load_schema(self.pack.base_dir, schema), None
        except SchemaUnavailable as exc:
            return None, str(exc)

    def _check_output(self, raw: Any, inp: dict[str, Any], layers: dict[str, LayerResult]) -> None:
        schema = self.spec["output"].get("schema")
        try:
            doc = self.adapter.parse(raw)
        except self.adapter.parse_errors as exc:
            if schema:
                layers[schema["layer"]].fail(Finding(schema["rule_id"], schema["layer"], "/", "unparseable", actual=type(exc).__name__))
            return
        if schema:
            lr = layers[schema["layer"]]
            validator, why = self._schema_provider(schema)
            if validator is None:
                lr.outcome = INCOMPLETE
                lr.note = why
            else:
                result = self.adapter.check_schema(validator, doc)
                if not result.ok:
                    lr.fail(Finding(schema["rule_id"], schema["layer"], result.field, "schema_invalid" if self.adapter.format != "xml" else "xsd_invalid", actual=result.message))
        for stage in self.spec.get("stages", []):
            ctx = Context(input=inp, params=self.params, doc=doc)
            if stage.get("derive"):
                ctx.derived = self.derived(inp)
            for check in stage["checks"]:
                self._run_check(check, ctx, doc, layers[check["layer"]])

    def _run_check(self, c: dict[str, Any], ctx: Context, doc: Any, lr: LayerResult) -> None:
        if "when" in c and not evaluate(c["when"], ctx):
            return
        t, rule, layer = c["type"], c["rule_id"], c["layer"]
        ev = lambda key: evaluate(c[key], ctx)  # noqa: E731
        if t == "present":
            for label, e in c["fields"].items():
                if not evaluate(e, ctx):
                    lr.fail(Finding(rule, layer, label, "missing"))
        elif t == "all_equal":
            if any(evaluate(a, ctx) != evaluate(b, ctx) for a, b in c["pairs"]):
                lr.fail(Finding(rule, layer, c["field"], c["kind"]))
        elif t == "equals":
            want, got = ev("expected"), ev("actual")
            if want != got:
                render = _raw if c.get("render") == "raw" else short
                lr.fail(Finding(rule, layer, c["field"], c.get("kind", "mismatch"), render(want), render(got)))
        elif t == "decimal_places":
            value, places = ev("value"), ev("places")
            if value is not None:
                text = str(value)
                frac = text.split(".")[1] if "." in text else ""
                if len(frac) != places:
                    lr.fail(Finding(rule, layer, c["field"], c.get("kind", "decimals"), str(places), str(len(frac))))
        elif t == "no_control_chars":
            for name, text in doc.texts():
                if has_control(text):
                    lr.fail(Finding(rule, layer, name, c.get("kind", "control_char")))
                    break
        elif t == "max_count":
            n, limit = len(ev("values")), ev("max")
            if n > limit:
                report = c.get("report", True)
                lr.fail(Finding(rule, layer, c["field"], c.get("kind", "occurrences"), str(limit) if report else None, str(n) if report else None))
        elif t == "decimal_equals":
            amt, ccy, want_amt, want_ccy = ev("amount"), ev("currency"), ev("expected_amount"), ev("expected_currency")
            try:
                got_amt = Decimal(str(amt)) if amt is not None else None
            except InvalidOperation:
                got_amt = None
            if got_amt is None or got_amt != want_amt or ccy != want_ccy:
                lr.fail(Finding(rule, layer, c["field"], c.get("kind", "mismatch"), f"{want_amt} {want_ccy}", f"{amt} {ccy}"))
        elif t == "preserved":
            self._preserved(c, ev("expected"), ev("actual"), doc, lr)

    def _preserved(self, c: dict[str, Any], want: Any, got: Any, doc: Any, lr: LayerResult) -> None:
        if want == got:
            return
        rule, layer = c["rule_id"], c["layer"]
        if isinstance(want, list):
            lr.fail(Finding(rule, layer, c["field"], "altered", f"lines={len(want)}", f"lines={len(got)}"))
            return
        got = "" if got is None else str(got)
        kind = "truncated" if want.startswith(got) and len(got) < len(want) else "altered"
        lr.fail(Finding(rule, layer, c["field"], kind, f"len={len(want)}", f"len={len(got)}"))
        stuffing = c.get("stuffing")
        missing = want[len(got) :] if kind == "truncated" else ""
        if stuffing and missing and len(missing) >= stuffing["min_len"]:
            probe = missing[: stuffing["min_len"]]
            for name, text in doc.texts():
                if probe in text and name not in stuffing["exclude"]:
                    lr.fail(Finding(stuffing["rule_id"], layer, name, "stuffed"))

    # ------------------------------------------------------------------ replay

    def _check_replay(self, obs: dict[str, Any], accepted_keys: list[Any], lr: LayerResult) -> None:
        rp = self.spec["replay"]
        n = int(rp.get("key_display_len", 8))
        ledger = obs.get(rp["ledger"], {})
        statuses = obs.get(rp["statuses"], {})
        limit = int(rp.get("max_settlements", 1))
        for key, entry in ledger.items():
            if entry["count"] > limit:
                lr.fail(Finding(rp["settled_twice_rule"], rp["layer"], f"ledger[{str(key)[:n]}]", "settled_twice", str(limit), str(entry["count"])))
        for key in accepted_keys:
            st = statuses.get(key)
            if st is None:
                lr.fail(Finding(rp["uncorrelated_rule"], rp["layer"], f"status[{str(key)[:n]}]", "uncorrelated", rp["final_status"], "none"))
            elif st != rp["final_status"]:
                lr.fail(Finding(rp.get("intermediate", {}).get(st, rp["final_status_rule"]), rp["layer"], f"status[{str(key)[:n]}]", "final_status", rp["final_status"], st))
        if lr.outcome == NOT_APPLICABLE:
            lr.outcome = PASS
