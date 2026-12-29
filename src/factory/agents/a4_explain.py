"""A4 explanation (L2): describes a deterministic alert for humans. Never decides, never blocks the alert."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from factory.harness.config import load_bundle
from factory.harness.runtime import Budget, Trace, build_agent

_NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])")


def make_explainer(client_factory: Any, timeout_s: float | None = None) -> Any:
    def explain(facts: dict[str, Any]) -> tuple[str, bool]:
        async def go() -> str:
            bundle = load_bundle("federation")
            definition = bundle.agent("a4-cutover-explainer")
            agent = build_agent(client_factory(), definition.name, [], Budget.default(bundle), Trace("a4", facts.get("rule_id", ""), definition.model, bundle=bundle))
            resp = await asyncio.wait_for(agent.run(facts), timeout=timeout_s or definition.deadline_s)
            return resp.text

        text = asyncio.run(go())
        blob = json.dumps(facts, default=str)
        ok = all(n in blob for n in _NUM.findall(text))
        return (text if ok else "[explanation withheld: contained numbers not present in the alert facts]"), ok

    return explain
