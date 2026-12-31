"""One Copilot SDK loop with synchronous model/tool guards and content-free lineage."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx
from copilot import CopilotClient, CopilotRequestContext, CopilotRequestHandler, CopilotWebSocketHandler, JsonRpcError, RuntimeConnection, StopError, Tool, ToolInvocation, ToolResult
from copilot.rpc import PermissionDecisionReject
from copilot.session_events import AssistantMessageData
from openai import APIError

from factory import obs
from factory.config import get_settings
from factory.contracts import Reason
from factory.governance import charter_for
from factory.harness.config import AgentDefinition, HarnessBundle, HarnessConfigError, Limits, load_bundle
from factory.harness.installation import runtime_binary
from factory.harness.models import ModelClient, ModelResponseError, message_text
from factory.policy import DETECTORS, POLICY_DENIED, RuntimePolicy, _record, evaluate, mask

MAX_TOOL_DENIALS = 3
MAX_TRACE_TEXT = 160
MAX_TRACE_ITEMS = 50
MAX_MODEL_BYTES = 2_000_000
_RESULT_FIELDS = ("status", "error", "reason", "rule_id", "executed", "escalated_to", "count")


class HarnessStopped(RuntimeError):
    pass


@dataclass
class Budget:
    max_plans: int
    max_llm_calls: int
    max_tokens: int
    plans: int = 0
    llm_calls: int = 0
    tokens: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    llm_latency_ms: list[float] = field(default_factory=list)
    exhausted: str | None = None
    on_update: Callable[[Budget], None] | None = field(default=None, repr=False)

    @classmethod
    def default(cls, bundle: HarnessBundle | None = None) -> Budget:
        limits = (bundle or load_bundle()).limits
        return cls(limits.max_plans, limits.max_llm_calls, limits.max_tokens)

    def constrain(self, limits: Limits) -> None:
        self.max_plans = min(self.max_plans, limits.max_plans)
        self.max_llm_calls = min(self.max_llm_calls, limits.max_llm_calls)
        self.max_tokens = min(self.max_tokens, limits.max_tokens)

    def persist(self) -> None:
        if self.on_update is not None:
            self.on_update(self)

    def snapshot(self) -> dict[str, Any]:
        return {
            "plans": self.plans,
            "llm_calls": self.llm_calls,
            "tokens": self.tokens,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "limits": {"plans": self.max_plans, "llm_calls": self.max_llm_calls, "tokens": self.max_tokens},
            "exhausted": self.exhausted,
            "llm_latency_ms_total": round(sum(self.llm_latency_ms), 1),
        }


@dataclass
class Trace:
    role: str
    run_id: str
    model: str | None
    events: list[dict[str, Any]] = field(default_factory=list)
    bundle: HarnessBundle | None = field(default=None, repr=False)

    def add(self, kind: str, **data: Any) -> None:
        self.events.append({"seq": len(self.events) + 1, "t": round(time.time(), 3), "kind": kind, **data})


def _digest_ref(text: str) -> dict[str, Any]:
    return {"sha256": hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16], "chars": len(text)}


def _redact_value(value: Any, depth: int = 0) -> Any:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return value if len(value) <= MAX_TRACE_TEXT else _digest_ref(value)
    if depth >= 4:
        return _digest_ref(json.dumps(value, ensure_ascii=False, default=str))
    if isinstance(value, dict):
        return {str(k): _redact_value(v, depth + 1) for k, v in list(value.items())[:MAX_TRACE_ITEMS]}
    if isinstance(value, list | tuple):
        items = [_redact_value(v, depth + 1) for v in list(value)[:MAX_TRACE_ITEMS]]
        return items + ([{"omitted_items": len(value) - MAX_TRACE_ITEMS}] if len(value) > MAX_TRACE_ITEMS else [])
    return _digest_ref(str(value))


def _safe_args(args: dict[str, Any]) -> dict[str, Any]:
    return {str(k): _redact_value(json.loads(json.dumps(v, ensure_ascii=False, default=str))) for k, v in args.items()}


def _summarise(result: Any) -> dict[str, Any]:
    text = result if isinstance(result, str) else json.dumps(result, default=str)
    summary = _digest_ref(text)
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        return summary
    if isinstance(parsed, dict):
        summary["keys"] = sorted(str(k) for k in parsed)[:20]
        summary.update({k: parsed[k] for k in _RESULT_FIELDS if isinstance(parsed.get(k), str | int | float | bool) and len(str(parsed[k])) <= 80})
    elif isinstance(parsed, list):
        summary["items"] = len(parsed)
    return summary


def governance_attributes(name: str, trace: Trace, bundle: HarnessBundle, policy: RuntimePolicy | None) -> dict[str, str]:
    charter = charter_for(name, set())
    return {
        "factory.agent.id": charter.agent_id,
        "factory.agent.autonomy": charter.autonomy,
        "factory.agent.owner": charter.owner,
        "factory.agent.sponsor": charter.sponsor,
        "factory.run_id": trace.run_id,
        "factory.prompt_version": bundle.prompt_version,
        "factory.harness.sha256": bundle.sha256,
        "factory.policy.version": f"{policy.policy_id}@{policy.version}" if policy is not None else "off",
    }


class GuardedInference(CopilotRequestHandler):
    def __init__(self, model: ModelClient, definition: AgentDefinition, budget: Budget, trace: Trace, policy: RuntimePolicy | None, session_id: str) -> None:
        self.model, self.definition, self.budget, self.trace, self.policy = model, definition, budget, trace, policy
        self.session_id = session_id
        self.failure: str | None = None
        self.denials = 0
        self.lock = asyncio.Lock()

    def stop(self, reason: str) -> httpx.Response:
        self.failure = reason
        self.trace.add("stopped", reason=reason)
        obs.event("agent.stopped", role=self.trace.role, run_id=self.trace.run_id, reason=reason)
        return httpx.Response(400, json={"error": {"code": reason, "message": reason, "type": "invalid_request_error"}})

    def reserve_unknown_usage(self) -> None:
        self.budget.exhausted = "usage_unknown"
        self.budget.tokens = self.budget.max_tokens
        self.budget.persist()

    async def open_websocket(self, ctx: CopilotRequestContext) -> CopilotWebSocketHandler:
        self.failure = Reason.TOOL_DENIED.value
        raise HarnessStopped(self.failure)

    async def send_request(self, request: httpx.Request, ctx: CopilotRequestContext) -> httpx.Response:
        async with self.lock:
            if self.failure:
                return self.stop(self.failure)
            if ctx.session_id != self.session_id or request.method != "POST" or str(request.url) != "https://factory-model.invalid/v1/chat/completions":
                return self.stop(Reason.SCOPE_DENIED.value)
            if len(request.content) > MAX_MODEL_BYTES:
                return self.stop(Reason.LIMIT_EXCEEDED.value)
            try:
                data = json.loads(request.content)
            except (ValueError, UnicodeError):
                return self.stop("InvalidModelRequest")
            if not isinstance(data, dict) or data.get("model") != self.definition.model or not isinstance(data.get("messages"), list) or data.get("stream"):
                return self.stop("InvalidModelRequest")
            if self.policy is not None:
                pre = evaluate(self.policy, "pre_model", self.definition.name, message_text(data["messages"]))
                _record(self.trace, "pre_model", pre)
                if pre.outcome == "deny":
                    return self.stop(POLICY_DENIED)
            budget = self.budget
            if budget.llm_calls >= budget.max_llm_calls or budget.tokens >= budget.max_tokens:
                budget.exhausted = "llm_calls" if budget.llm_calls >= budget.max_llm_calls else "tokens"
                self.trace.add("budget_exhausted", limit=budget.exhausted)
                return self.stop(Reason.BUDGET_EXHAUSTED.value)
            budget.llm_calls += 1
            budget.persist()
            start = time.perf_counter()
            try:
                response = await self._complete(data, ctx)
            except (APIError, httpx.HTTPError, TimeoutError, ModelResponseError) as exc:
                self.reserve_unknown_usage()
                return self.stop(stop_code(exc))
            if not isinstance(response, dict):
                self.reserve_unknown_usage()
                return self.stop("InvalidModelResponse")
            usage = response.get("usage")
            if not isinstance(usage, dict) or any(isinstance(usage.get(k), bool) or not isinstance(usage.get(k), int) or usage[k] < 0 for k in ("prompt_tokens", "completion_tokens", "total_tokens")):
                self.reserve_unknown_usage()
                return self.stop("UsageIncomplete")
            if usage["total_tokens"] < usage["prompt_tokens"] + usage["completion_tokens"]:
                self.reserve_unknown_usage()
                return self.stop("UsageIncomplete")
            budget.tokens += usage["total_tokens"]
            budget.input_tokens += usage["prompt_tokens"]
            budget.output_tokens += usage["completion_tokens"]
            latency = (time.perf_counter() - start) * 1000
            budget.llm_latency_ms.append(latency)
            budget.persist()
            if budget.tokens > budget.max_tokens:
                budget.exhausted = "tokens"
                self.trace.add("budget_exhausted", limit="tokens", tokens=budget.tokens)
                return self.stop(Reason.BUDGET_EXHAUSTED.value)
            choices = response.get("choices")
            if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict) or not isinstance(choices[0].get("message"), dict):
                return self.stop("InvalidModelResponse")
            message = choices[0]["message"]
            tool_calls = message.get("tool_calls") or []
            if not isinstance(tool_calls, list) or any(
                not isinstance(call, dict) or not isinstance(call.get("function"), dict) or not isinstance(call["function"].get("name"), str) or not isinstance(call["function"].get("arguments"), str)
                for call in tool_calls
            ):
                return self.stop("InvalidModelResponse")
            if self.policy is not None:
                post = evaluate(self.policy, "post_model", self.definition.name, message_text([message]))
                _record(self.trace, "post_model", post)
                if post.outcome == "deny":
                    return self.stop(POLICY_DENIED)
                if post.outcome == "transform" and isinstance(message.get("content"), str):
                    spans = [s for rule in post.rules if rule.action == "transform" and rule.detector for s in DETECTORS[rule.detector](message["content"])]
                    message["content"] = mask(message["content"], spans)
            calls = [c["function"]["name"] for c in tool_calls]
            for name in calls:
                if name not in self.definition.tools:
                    self.denials += 1
                    self.trace.add("tool_denied", tool=name, reason=Reason.TOOL_DENIED.value)
                    obs.event("security.denied", action="tool_call", tool=name, role=self.trace.role, reason=Reason.TOOL_DENIED.value)
                    obs.denials.add(1, {"action": "tool_call"})
            self.trace.add("llm_call", n=budget.llm_calls, tokens=usage["total_tokens"], latency_ms=round(latency, 1), requested_tools=calls)
            obs.event("agent.llm_usage", role=self.trace.role, run_id=self.trace.run_id, model=self.definition.model, total_tokens=usage["total_tokens"], latency_ms=round(latency, 1))
            obs.llm_tokens.add(usage["total_tokens"], {"role": self.trace.role, "model": self.definition.model})
            if self.denials >= MAX_TOOL_DENIALS:
                return self.stop(Reason.TOOL_DENIED.value)
            return httpx.Response(200, json=response)

    async def _complete(self, request: dict[str, Any], ctx: CopilotRequestContext) -> dict[str, Any]:
        operation = asyncio.create_task(self.model.complete(request, self.definition))
        cancelled = asyncio.create_task(ctx.cancel_event.wait())
        try:
            async with asyncio.timeout(self.definition.llm_timeout_s * (self.definition.llm_max_retries + 1)):
                done, _ = await asyncio.wait((operation, cancelled), return_when=asyncio.FIRST_COMPLETED)
                if cancelled in done:
                    raise asyncio.CancelledError
                return operation.result()
        finally:
            operation.cancel()
            cancelled.cancel()
            await asyncio.gather(operation, cancelled, return_exceptions=True)


@dataclass(frozen=True)
class AgentResponse:
    text: str


class HarnessAgent:
    def __init__(self, model: ModelClient, definition: AgentDefinition, bundle: HarnessBundle, tools: list[Tool], budget: Budget, trace: Trace, plan_tools: set[str]) -> None:
        self.model, self.definition, self.bundle, self.tools, self.budget, self.trace, self.plan_tools = model, definition, bundle, tools, budget, trace, plan_tools
        self.policy = bundle.policy()

    async def run(self, context: str | dict[str, Any]) -> AgentResponse:
        try:
            async with asyncio.timeout(self.definition.deadline_s):
                return await self._run(context)
        except (OSError, JsonRpcError) as exc:
            obs.event("agent.runtime_failed", role=self.trace.role, run_id=self.trace.run_id, reason=type(exc).__name__)
            raise HarnessStopped(Reason.LLM_UNAVAILABLE.value) from exc

    async def _run(self, context: str | dict[str, Any]) -> AgentResponse:
        settings = get_settings()
        if version("microsoft-copilot-sdk") != self.bundle.sdk_version:
            raise HarnessConfigError("pinned Copilot runtime is unavailable; run make harness-runtime")
        cli = runtime_binary()
        session_id = str(uuid.uuid4())
        inference = GuardedInference(self.model, self.definition, self.budget, self.trace, self.policy, session_id)
        lock = asyncio.Lock()
        guarded = [replace(t, handler=self._handler(t, inference, lock), skip_permission=True) for t in self.tools]
        state_root = settings.bank_data_dir(self.bundle.scope) / "copilot"
        state_root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="session-", dir=state_root) as directory:
            root = Path(directory)
            skills = self.bundle.materialize_skills(root, self.definition)
            client = CopilotClient(
                mode="empty",
                runtime=RuntimeConnection.for_spawned_stdio(
                    path=str(cli),
                    base_directory=str(root / "state"),
                    working_directory=str(root),
                    env={**{k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "TMPDIR") if k in os.environ}, "HOME": str(root), "COPILOT_SKIP_CLI_DOWNLOAD": "1"},
                ),
                github={"use_logged_in_user": False},
                models={"request_handler": inference},
                observability={"log_level": "error"},
            )
            with obs.tracer.start_as_current_span(f"invoke_agent {self.definition.name}", attributes=governance_attributes(self.definition.name, self.trace, self.bundle, self.policy)):
                try:
                    await client.start()
                    status = await client.get_status()
                    if status.version != self.bundle.runtime_version:
                        raise HarnessConfigError("Copilot SDK/runtime version mismatch")
                    session = await client.create_session(
                        session_id=session_id,
                        model="factory/configured",
                        inference={
                            "providers": [{"name": "factory", "type": "openai", "base_url": "https://factory-model.invalid/v1", "wire_api": "completions", "api_key": "host-owned-transport"}],
                            "models": [{"provider": "factory", "id": "configured", "model_id": self.definition.model, "wire_model": self.definition.model}],
                        },
                        tools={"definitions": guarded, "available_tools": [f"custom:{t.name}" for t in guarded]},
                        permissions={"on_request": lambda request, invocation: PermissionDecisionReject(feedback="Only the factory's guarded typed tools are permitted")},
                        agents={
                            "definitions": [
                                {
                                    "name": self.definition.name,
                                    "description": self.definition.description,
                                    "prompt": self.definition.prompt,
                                    "tools": list(self.definition.tools),
                                    "skills": list(self.definition.skills),
                                    "infer": False,
                                }
                            ],
                            "selected": self.definition.name,
                            "included_builtin_agents": [],
                        },
                        skills={"enabled": True, "directories": [str(skills)], "included_builtin_skills": []},
                        working_directory=str(root),
                        github={"capi": {"enabled": False}, "telemetry_enabled": False},
                        enable_config_discovery=False,
                        hooks={"enable_repository_hooks": False},
                        state={"enable_cross_session_store": False, "infinite_sessions": {"enabled": False}},
                        events={"streaming": False},
                    )
                    self.trace.add("harness_loaded", **self.bundle.ref(), agent=self.definition.name)
                    if self.policy is not None:
                        self.trace.add("policy_loaded", **self.policy.ref())
                    payload = {
                        "input": context,
                        "limits": self.budget.snapshot()["limits"],
                        "max_optional_drills": self.definition.max_optional_drills,
                        "resources": self.bundle.resources(self.definition),
                    }
                    try:
                        async with asyncio.timeout(self.definition.deadline_s):
                            try:
                                response = await session.send_and_wait(json.dumps(payload, ensure_ascii=False), timeout=self.definition.deadline_s)
                            except JsonRpcError as exc:
                                reason = inference.failure or Reason.LLM_UNAVAILABLE.value
                                obs.event("agent.session_failed", role=self.trace.role, run_id=self.trace.run_id, reason=reason)
                                raise HarnessStopped(reason) from exc
                    finally:
                        await session.disconnect()
                    if inference.failure:
                        raise HarnessStopped(inference.failure)
                    if response is None or not isinstance(response.data, AssistantMessageData):
                        raise HarnessStopped("ResponseIncomplete")
                    return AgentResponse(response.data.content)
                finally:
                    pending_error = sys.exception()
                    try:
                        await client.stop()
                    except* StopError as errors:
                        obs.event("agent.shutdown_failed", role=self.trace.role, run_id=self.trace.run_id, errors=len(errors.exceptions))
                        if pending_error is None:
                            raise HarnessStopped("RuntimeShutdownFailed") from errors

    def _handler(self, tool: Tool, inference: GuardedInference, lock: asyncio.Lock):
        async def invoke(invocation: ToolInvocation) -> ToolResult:
            async with lock:
                if inference.failure or invocation.session_id != inference.session_id or tool.name not in self.definition.tools:
                    return ToolResult(text_result_for_llm=Reason.TOOL_DENIED.value, result_type="denied")
                args = invocation.arguments
                if not isinstance(args, dict):
                    return ToolResult(text_result_for_llm="InvalidToolArguments", result_type="failure")
                if tool.name in self.plan_tools:
                    if self.budget.plans >= self.budget.max_plans:
                        self.budget.exhausted = "plans"
                        inference.stop(Reason.BUDGET_EXHAUSTED.value)
                        return ToolResult(text_result_for_llm=Reason.BUDGET_EXHAUSTED.value, result_type="denied")
                    self.budget.plans += 1
                    self.budget.persist()
                if self.policy is not None:
                    pre = evaluate(self.policy, "pre_tool", self.definition.name, json.dumps(args, ensure_ascii=False), tool.name, args)
                    _record(self.trace, "pre_tool", pre, tool.name)
                    if pre.outcome in ("deny", "escalate"):
                        rule = pre.rule
                        data = {"status": pre.outcome, "reason": POLICY_DENIED if pre.outcome == "deny" else "PolicyEscalated", "executed": False}
                        if rule is not None:
                            data.update(rule_id=rule.rule_id, escalated_to=rule.escalate_to)
                        return ToolResult(text_result_for_llm=json.dumps(data), result_type="denied")
                if tool.handler is None:
                    raise HarnessConfigError(f"tool has no handler: {tool.name}")
                start = time.perf_counter()
                with obs.tracer.start_as_current_span(f"execute_tool {tool.name}") as span:
                    result = tool.handler(invocation)
                    if not isinstance(result, ToolResult):
                        result = await result
                    if self.policy is not None:
                        post = evaluate(self.policy, "post_tool", self.definition.name, result.text_result_for_llm, tool.name, args)
                        _record(self.trace, "post_tool", post, tool.name)
                        if post.outcome == "deny":
                            result = ToolResult(text_result_for_llm=POLICY_DENIED, result_type="denied")
                        elif post.outcome == "transform":
                            result = replace(result, text_result_for_llm=mask(result.text_result_for_llm, post.spans))
                    summary = _summarise(result.text_result_for_llm)
                    span.set_attributes({"factory.tool.result_sha256": summary["sha256"], "factory.tool.result_chars": summary["chars"]})
                    self.trace.add("tool_call", tool=tool.name, args=_safe_args(args), result=summary, ms=round((time.perf_counter() - start) * 1000, 1))
                    obs.event("agent.tool_call", role=self.trace.role, run_id=self.trace.run_id, tool=tool.name)
                    return result

        return invoke


def build_agent(client: ModelClient, name: str, tools: list[Tool], budget: Budget, trace: Trace, plan_tools: set[str] | None = None) -> HarnessAgent:
    charter_for(name, {t.name for t in tools})
    bundle = trace.bundle or load_bundle("federation" if name == "a4-cutover-explainer" else None)
    definition = bundle.agent(name)
    available = {t.name for t in tools}
    if set(definition.tools) - available:
        raise HarnessConfigError(f"configured tools not bound for {name}: {sorted(set(definition.tools) - available)}")
    bundle.policy()
    budget.constrain(definition.limits)
    return HarnessAgent(client, definition, bundle, [t for t in tools if t.name in definition.tools], budget, trace, plan_tools or set())


def stop_code(exc: BaseException) -> str:
    if isinstance(exc, HarnessStopped):
        return str(exc)
    message = str(exc)
    for code in (Reason.BUDGET_EXHAUSTED.value, POLICY_DENIED, Reason.TOOL_DENIED.value, "UsageIncomplete", "ResponseIncomplete", Reason.LLM_UNAVAILABLE.value):
        if code in message:
            return code
    chain = [exc, *([exc.__cause__] if exc.__cause__ else []), *([exc.__context__] if exc.__context__ else [])]
    for error in chain:
        if getattr(error, "code", None) == "content_filter" or "content_filter" in str(error) or "ResponsibleAIPolicyViolation" in str(error):
            return Reason.CONTENT_FILTERED.value
        if isinstance(error, APIError | httpx.HTTPError | TimeoutError) or type(error).__name__ in {"APITimeoutError", "APIConnectionError", "RateLimitError", "InternalServerError"}:
            return Reason.LLM_UNAVAILABLE.value
    return type(exc).__name__


def extract_json(text: str) -> Any:
    start = min((i for i in (text.find("{"), text.find("[")) if i >= 0), default=-1)
    if start < 0:
        raise ValueError("no json")
    depth = 0
    opener = text[start]
    closer = "}" if opener == "{" else "]"
    in_str = esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return json.loads(text[start : i + 1])
    raise ValueError("unterminated json")
