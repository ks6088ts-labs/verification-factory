"""Model transports. The SDK owns the agent loop; these supply one bounded completion at a time."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Sequence
from typing import Any, Protocol

from factory.harness.config import AgentDefinition

Messages = Sequence[dict[str, Any]]
Script = Callable[[Messages], str | tuple[str, dict[str, Any]] | dict[str, Any]]


class ModelClient(Protocol):
    async def complete(self, request: dict[str, Any], definition: AgentDefinition) -> dict[str, Any]: ...


class AzureModel:
    async def complete(self, request: dict[str, Any], definition: AgentDefinition) -> dict[str, Any]:
        from openai import AsyncAzureOpenAI

        from factory.config import get_settings
        from factory.contracts import Reason
        from factory.runtime import credential

        settings = get_settings()
        if not settings.aoai_endpoint or definition.model not in settings.model_deployments:
            raise RuntimeError(Reason.LLM_UNAVAILABLE.value)

        async def token() -> str:
            access = await asyncio.to_thread(credential().get_token, "https://cognitiveservices.azure.com/.default")
            return access.token

        async with AsyncAzureOpenAI(
            azure_endpoint=settings.aoai_endpoint,
            azure_ad_token_provider=token,
            api_version=settings.aoai_api_version,
            timeout=definition.llm_timeout_s,
            max_retries=definition.llm_max_retries,
        ) as client:
            response = await client.chat.completions.create(**{**request, "model": definition.model, "stream": False})
            return response.model_dump(mode="json")


class ScriptedModel:
    """Offline provider used through the real SDK loop, never a replacement agent loop."""

    def __init__(self, policy: Script) -> None:
        self.policy = policy
        self.calls = 0

    async def complete(self, request: dict[str, Any], definition: AgentDefinition) -> dict[str, Any]:
        self.calls += 1
        step = self.policy(request["messages"])
        if isinstance(step, dict):
            return step
        message: dict[str, Any] = {"role": "assistant", "content": step if isinstance(step, str) else None}
        if isinstance(step, tuple):
            message["tool_calls"] = [{"id": f"call-{self.calls}", "type": "function", "function": {"name": step[0], "arguments": json.dumps(step[1], ensure_ascii=False)}}]
        return {
            "id": f"scripted-{self.calls}",
            "object": "chat.completion",
            "created": 1,
            "model": definition.model,
            "choices": [{"index": 0, "message": message, "finish_reason": "stop" if isinstance(step, str) else "tool_calls"}],
            "usage": {"prompt_tokens": 400, "completion_tokens": 120, "total_tokens": 520},
        }


def message_text(messages: Messages) -> str:
    return "\n".join(json.dumps(m, ensure_ascii=False) for m in messages)


def tool_results(messages: Messages) -> list[str]:
    return [str(m.get("content", "")) for m in messages if m.get("role") == "tool"]


def last_user_or_tool_text(messages: Messages) -> str:
    for message in reversed(messages):
        if message.get("role") in ("user", "tool"):
            content = message.get("content", "")
            if isinstance(content, list):
                return "\n".join(str(c.get("text", "")) for c in content if isinstance(c, dict))
            return str(content)
    return ""
