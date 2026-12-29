"""Typed probe catalogue -> concrete cases. Probes have no golden entry: the oracle judges them by its reference model."""

from __future__ import annotations

import json
import random
import uuid
from pathlib import Path
from typing import Any

from factory.contracts import BankProfile

CHARSETS = {
    "ascii": "ABCDEFGHJKLMNPQRSTUVWXYZ",
    "halfwidth-kana": "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜ",
    "fullwidth-kana": "アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワ",
    "latin-accented": "ÁÉÍÓÚÀÈÌÒÙÂÊÎÔÛÄËÏÖÜÇÑ",
}
MAX_PROBES_PER_PLAN = 12


class ProbeError(ValueError):
    pass


def load_catalog(kit_dir: Path) -> dict[str, Any]:
    return json.loads((kit_dir / "probes" / "catalog.json").read_text())


def _base(profile: BankProfile, rng: random.Random, n: int) -> dict[str, Any]:
    return {
        "msg_type": "CT01",
        "sender_ref": f"PRB{n:010d}",
        "e2e_ref": f"PRB-E2E-{n:06d}",
        "txn_id": f"PRBTX{n:08d}",
        "uetr": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
        "value_date": "20261102",
        "amount_minor": 10_000 + n,
        "currency": profile.currency,
        "debtor": {"name": "Probe Debtor", "address": [], "account": f"{1_000_000 + n % 8_999_999}", "bic": profile.bic},
        "creditor": {"name": "Probe Creditor", "address": [], "account": f"{2_000_000 + n % 7_999_999}", "bic": profile.peer_bic},
        "remittance": ["PROBE"],
        "charge_code": "SHA",
        "purpose": None,
    }


def _text(charset: str, length: int, rng: random.Random) -> str:
    alphabet = CHARSETS[charset]
    return "".join(rng.choice(alphabet) for _ in range(length))


def _clamp(value: Any, spec: dict[str, int], name: str) -> int:
    try:
        v = int(value)
    except (TypeError, ValueError) as exc:
        raise ProbeError(f"{name} must be an integer") from exc
    if not spec["min"] <= v <= spec["max"]:
        raise ProbeError(f"{name} out of range {spec['min']}..{spec['max']}")
    return v


def _choice(value: Any, allowed: list[str], name: str) -> str:
    if value not in allowed:
        raise ProbeError(f"{name} must be one of {allowed}")
    return str(value)


def build_probe_cases(probe: dict[str, Any], catalog: dict[str, Any], profile: BankProfile, seq: int, seed: int = 7) -> list[dict[str, Any]]:
    """Validates a probe request against the catalogue and returns 1..n concrete cases (never executes code)."""
    spec = next((p for p in catalog["probes"] if p["probe_id"] == probe.get("probe_id")), None)
    if spec is None:
        raise ProbeError("unknown probe_id")
    params = probe.get("params", {}) or {}
    ps = spec["params"]
    rng = random.Random(seed * 100_003 + seq)
    pid = spec["probe_id"]
    base = _base(profile, rng, seq)
    case: dict[str, Any] = {
        "case_id": f"PRB-{seq:04d}",
        "probe_id": pid,
        "params": params,
        "rule_ids": spec["rule_ids"],
        "intent": spec["purpose"],
        "scope": "probe",
        "bank_id": profile.bank_id,
        "mandatory": False,
        "kind": "convert",
    }
    if pid == "text_length":
        f = _choice(params.get("field"), ps["field"], "field")
        length = _clamp(params.get("length"), ps["length"], "length")
        cs = _choice(params.get("charset", "ascii"), ps["charset"], "charset")
        value = _text(cs, length, rng)
        if f == "remittance":
            base["remittance"] = [value[i : i + 35] for i in range(0, len(value), 35)]
        elif f == "creditor_name":
            base["creditor"]["name"] = value
        elif f == "debtor_name":
            base["debtor"]["name"] = value
        else:
            base["debtor"]["address"] = [value[i : i + 70] for i in range(0, len(value), 70)][:7]
        case["input"] = base
    elif pid == "remittance_lines":
        lines = _clamp(params.get("lines"), ps["lines"], "lines")
        ll = _clamp(params.get("line_length", 35), ps["line_length"], "line_length")
        cs = _choice(params.get("charset", "ascii"), ps["charset"], "charset")
        base["remittance"] = [_text(cs, ll, rng) for _ in range(lines)]
        case["input"] = base
    elif pid == "amount_edge":
        kind = _choice(params.get("kind"), ps["kind"], "kind")
        base["amount_minor"] = {"min_unit": 1, "max_allowed": 999_999_999_999, "over_max": 1_000_000_000_000, "zero": 0, "negative": -5, "large_round": 100_000_000_000}[kind]
        case["input"] = base
    elif pid == "identifier_edge":
        f = _choice(params.get("field"), ps["field"], "field")
        length = _clamp(params.get("length"), ps["length"], "length")
        base[f] = ("ID" + "9" * 40)[:length]
        case["input"] = base
    elif pid == "resend":
        variant = _choice(params.get("variant"), ps["variant"], "variant")
        changed = json.loads(json.dumps(base))
        if variant == "same_uetr_changed_amount":
            changed["amount_minor"] += 1
        elif variant == "same_uetr_changed_creditor":
            changed["creditor"]["name"] = "Changed Creditor"
        case.update(kind="replay", inputs={"A": base, "B": changed}, steps=[{"send": "A"}, {"send": "B"}])
    elif pid == "response_pattern":
        variant = _choice(params.get("variant"), ps["variant"], "variant")
        if variant in ("duplicate_response", "reordered_responses"):
            rail = {"duplicate_response": True} if variant == "duplicate_response" else {"reorder_responses": True}
            case.update(kind="replay", inputs={"A": base}, steps=[{"send": "A"}], rail=rail)
        else:
            n = 2 if variant == "shared_e2e_pair" else 3
            inputs = {}
            for i in range(n):
                b = _base(profile, rng, seq * 10 + i)
                b["e2e_ref"] = base["e2e_ref"]
                inputs[chr(65 + i)] = b
            case.update(kind="replay", inputs=inputs, steps=[{"send": k} for k in inputs])
    else:  # pragma: no cover - catalogue and code out of sync
        raise ProbeError("probe not implemented")
    return [case]


# Fixed order used by the AI-off baseline (generic coverage sweep, independent of observed failures).
BASELINE_PLANS: list[list[dict[str, Any]]] = [
    [{"probe_id": "amount_edge", "params": {"kind": k}} for k in ("min_unit", "max_allowed", "over_max", "zero", "negative", "large_round")],
    [{"probe_id": "identifier_edge", "params": {"field": f, "length": n}} for f in ("e2e_ref", "txn_id", "sender_ref") for n in (1, 35)],
    [{"probe_id": "resend", "params": {"variant": v}} for v in ("identical", "same_uetr_changed_amount", "same_uetr_changed_creditor")]
    + [{"probe_id": "response_pattern", "params": {"variant": v}} for v in ("duplicate_response", "reordered_responses", "shared_e2e_pair")],
    [{"probe_id": "text_length", "params": {"field": f, "length": n, "charset": "ascii"}} for f in ("remittance", "creditor_name", "debtor_name") for n in (140, 141)],
    [{"probe_id": "remittance_lines", "params": {"lines": n, "line_length": 35, "charset": "ascii"}} for n in (1, 4, 5, 8)],
]
