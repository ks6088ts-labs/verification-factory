"""Executes a test case against a gateway build and the rail twin, producing an observation for the oracle."""

from __future__ import annotations

from typing import Any

from factory.iso.legacy import LegacyTransfer
from factory.sut.gateway import Gateway
from factory.twin.rail import RailScenario, RailTwin


def normalise_case(case: dict[str, Any]) -> dict[str, Any]:
    if "inputs" not in case:
        case = {**case, "inputs": {"main": case["input"]}, "steps": [{"send": "main"}]}
    return case


def execute_case(case: dict[str, Any], build: str, currency: str = "JPY", mutant: str | None = None, gateway_cls: type[Gateway] = Gateway) -> dict[str, Any]:
    """``gateway_cls`` lets mutation analysis substitute a mutated gateway implementation (verigate.mutation)."""
    case = normalise_case(case)
    gateway = gateway_cls(build, currency=currency, mutant=mutant)
    rail = RailTwin(RailScenario(**case.get("rail", {})))
    outcomes: list[dict[str, Any]] = []
    for i, step in enumerate(case["steps"]):
        ref = step["send"]
        transfer = LegacyTransfer.from_dict(case["inputs"][ref])
        out = gateway.submit(transfer, rail)
        outcomes.append({"step": i, "input_ref": ref, **out.to_dict()})
    final_statuses = dict(outcomes[-1]["statuses_by_uetr"]) if outcomes else {}
    for o in outcomes:
        final_statuses.update(o["statuses_by_uetr"])
    return {
        "case_id": case["case_id"],
        "build": build,
        "mutant": mutant,
        "outcomes": outcomes,
        "ledger": {u: {"count": s.count, "amount": str(s.amount), "currency": s.currency} for u, s in rail.ledger.items()},
        "statuses_by_uetr": final_statuses,
    }
