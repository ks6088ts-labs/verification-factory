"""Model transports. The SDK owns the agent loop; these supply one bounded completion at a time."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Sequence
from typing import Any, Protocol

from factory.governance import is_reasoning_model
from factory.harness.config import AgentDefinition

Messages = Sequence[dict[str, Any]]
Script = Callable[[Messages], str | tuple[str, dict[str, Any]] | dict[str, Any]]


class ModelResponseError(RuntimeError):
    """A model answer that cannot be used. The message is the stop reason, never model output."""


class ModelClient(Protocol):
    async def complete(self, request: dict[str, Any], definition: AgentDefinition) -> dict[str, Any]: ...


def _text(content: Any) -> str:
    if isinstance(content, list):
        return "\n".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    return "" if content is None else str(content)


def _call_ids(message: dict[str, Any]) -> tuple[str, ...]:
    return tuple(call["id"] for call in message.get("tool_calls") or [])


class ResponsesAdapter:
    """Translates the SDK's chat-completions turns to stateless Responses API calls.

    GPT-6 models accept function tools with reasoning only on the Responses API. Nothing is stored by the service, so
    the encrypted reasoning of earlier turns is kept here, for one agent run, and sent back with the calls it led to.
    """

    def __init__(self) -> None:
        self._order: dict[tuple[str, ...], list[dict[str, Any]]] = {}

    def request(self, chat: dict[str, Any], definition: AgentDefinition) -> dict[str, Any]:
        body: dict[str, Any] = {"model": definition.model, "input": self._input(chat["messages"]), "store": False, "stream": False}
        if tools := chat.get("tools"):
            # Responses defaults to strict schemas and chat completions does not: keep the SDK's behaviour.
            body["tools"] = [{"type": "function", "strict": False, **tool["function"]} for tool in tools]
        choice = chat.get("tool_choice")
        if choice is not None:
            body["tool_choice"] = {"type": "function", "name": choice["function"]["name"]} if isinstance(choice, dict) else choice
        if chat.get("parallel_tool_calls") is not None:
            body["parallel_tool_calls"] = chat["parallel_tool_calls"]
        limit = chat.get("max_completion_tokens") or chat.get("max_tokens")
        if limit:
            body["max_output_tokens"] = limit
        if is_reasoning_model(definition.model):
            body["reasoning"] = {"effort": definition.reasoning_effort}
            body["include"] = ["reasoning.encrypted_content"]
        else:
            body.update({key: chat[key] for key in ("temperature", "top_p") if chat.get(key) is not None})
        return body

    def _input(self, messages: Messages) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for message in messages:
            if message["role"] == "tool":
                items.append({"type": "function_call_output", "call_id": message["tool_call_id"], "output": _text(message.get("content"))})
            elif message["role"] == "assistant":
                items += self._assistant(message)
            else:
                items.append({"role": message["role"], "content": _text(message.get("content"))})
        return items

    def _assistant(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        calls = {call["id"]: {"type": "function_call", "call_id": call["id"], "name": call["function"]["name"], "arguments": call["function"]["arguments"]} for call in message.get("tool_calls") or []}
        text = _text(message.get("content"))
        spoken = [{"role": "assistant", "content": text}] if text else []
        order = self._order.get(_call_ids(message)) if calls else None
        if order is None:
            return [*spoken, *calls.values()]
        # Text and arguments come from the SDK's history, not from the stored turn: the runtime policy may have masked them.
        items: list[dict[str, Any]] = []
        for item in order:
            if item["type"] == "reasoning":
                items.append(item)
            elif item["type"] == "function_call":
                items.append(calls[item["call_id"]])
            elif spoken:
                items.append({**spoken.pop(), **({"phase": item["phase"]} if item.get("phase") else {})})
        return [*items, *spoken]

    def response(self, data: dict[str, Any]) -> dict[str, Any]:
        """Returns a chat completion. Anything incomplete or unknown is an error, never an empty answer."""
        reason = (data.get("incomplete_details") or {}).get("reason")
        if reason == "content_filter" or (data.get("error") or {}).get("code") == "content_filter":
            raise ModelResponseError("content_filter")
        if data.get("status") != "completed":
            raise ModelResponseError("ResponseIncomplete")
        texts: list[str] = []
        refusals: list[str] = []
        calls: list[dict[str, Any]] = []
        order: list[dict[str, Any]] = []
        for item in data.get("output") or []:
            if item["type"] == "message":
                texts += [part["text"] for part in item["content"] if part["type"] == "output_text"]
                refusals += [part["refusal"] for part in item["content"] if part["type"] == "refusal"]
                order.append({"type": "message", "phase": item.get("phase")})
            elif item["type"] == "function_call":
                calls.append({"id": item["call_id"], "type": "function", "function": {"name": item["name"], "arguments": item["arguments"]}})
                order.append({"type": "function_call", "call_id": item["call_id"]})
            elif item["type"] == "reasoning":
                order.append({"type": "reasoning", "summary": item.get("summary") or [], "encrypted_content": item.get("encrypted_content")})
            else:
                raise ModelResponseError("ResponseIncomplete")
        message: dict[str, Any] = {"role": "assistant", "content": "".join(texts) or None}
        if refusals:
            message["refusal"] = "".join(refusals)
        if calls:
            message["tool_calls"] = calls
            self._order[_call_ids(message)] = order
        usage = data.get("usage") or {}
        return {
            "id": data["id"],
            "object": "chat.completion",
            "created": int(data.get("created_at") or 0),
            "model": data["model"],
            "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if calls else "stop"}],
            "usage": {"prompt_tokens": usage.get("input_tokens"), "completion_tokens": usage.get("output_tokens"), "total_tokens": usage.get("total_tokens")},
        }


class AzureModel:
    """One instance serves one agent run, because it keeps that run's reasoning items."""

    def __init__(self) -> None:
        self._adapter = ResponsesAdapter()
        self._token: Callable[[], str] | None = None

    async def complete(self, request: dict[str, Any], definition: AgentDefinition) -> dict[str, Any]:
        from azure.identity import get_bearer_token_provider
        from openai import AsyncOpenAI

        from factory.config import get_settings
        from factory.contracts import Reason
        from factory.runtime import credential

        settings = get_settings()
        if not settings.aoai_endpoint or definition.model not in settings.model_deployments:
            raise RuntimeError(Reason.LLM_UNAVAILABLE.value)

        async def token() -> str:
            if self._token is None:  # caches the token between the calls of this run
                self._token = get_bearer_token_provider(credential(), "https://cognitiveservices.azure.com/.default")
            return await asyncio.to_thread(self._token)

        async with AsyncOpenAI(
            base_url=f"{settings.aoai_endpoint.rstrip('/')}/openai/v1/",
            api_key=token,
            timeout=definition.llm_timeout_s,
            max_retries=definition.llm_max_retries,
        ) as client:
            response = await client.responses.create(**self._adapter.request(request, definition))
            return self._adapter.response(response.model_dump(mode="json"))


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
