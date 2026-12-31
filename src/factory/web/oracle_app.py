"""Oracle service (own identity, own image with the golden catalogue). Easy Auth admits only this bank's worker."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from factory.config import get_settings
from factory.oracle.engine import Oracle
from factory.web.common import add_common


def create_oracle_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=f"Oracle — {s.bank_id}", docs_url=None, redoc_url=None)
    add_common(app, f"oracle:{s.bank_id}")
    oracle = Oracle(s.kit_dir, s.golden_dir, s.bank_id)

    @app.post("/evaluate")
    def evaluate(body: dict[str, Any]) -> dict[str, Any]:
        return oracle.evaluate(body["case"], body["observation"])

    @app.post("/evaluate-batch")
    def evaluate_batch(body: dict[str, Any]) -> dict[str, Any]:
        items = body.get("items", [])[:100]
        return {"verdicts": [oracle.evaluate(i["case"], i["observation"]) for i in items]}

    @app.get("/rules")
    def rules() -> dict[str, Any]:
        return {"version": oracle.rule_version, "rule_ids": sorted(r["rule_id"] for r in oracle.profile["rules"]), "golden_entries": len(oracle.golden)}

    return app
