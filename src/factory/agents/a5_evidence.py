"""A5 drafts only; artifact and numerical verification remains in factory.evidence."""

from __future__ import annotations

from typing import Any

from factory.harness.models import ModelClient
from factory.harness.runtime import Budget, Trace, build_agent, extract_json, stop_code


async def draft_narrative(client: ModelClient, facts: dict[str, Any], artifact_ids: list[str], budget: Budget, trace: Trace) -> tuple[dict[str, Any], str]:
    agent = build_agent(client, "a5-evidence", [], budget, trace)
    try:
        response = await agent.run({"facts": facts, "artifact_ids": artifact_ids})
        data = extract_json(response.text)
    except (RuntimeError, ValueError, TimeoutError) as exc:
        trace.add("stopped", reason=stop_code(exc))
        return {}, f"llm_unavailable:{stop_code(exc)}"
    if not isinstance(data, dict):
        trace.add("stopped", reason="InvalidNarrative")
        return {}, "llm_unavailable:InvalidNarrative"
    return data, "drafted"
