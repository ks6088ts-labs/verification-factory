"""Runtime hardening: fail-closed tool denial, content-free traces, bounded model calls, queue safety, monitor
readiness and run-level lineage spans. All offline: scripted clients, fake queues, in-memory spans."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from factory.config import reset_settings_cache
from factory.contracts import Reason, RunStatus
from factory.harness.models import ScriptedModel
from factory.harness.runtime import MAX_TOOL_DENIALS, Budget, Trace, _safe_args, _summarise, build_agent, stop_code
from factory.harness.tools import tool


def _drill_tools(calls: list[str]):
    @tool(name="get_permit", description="permit")
    def get_permit() -> str:
        calls.append("get_permit")
        return json.dumps({"status": "ok", "env_id": "sim-bank-a-01", "note": "x" * 500})

    @tool(name="run_drill", description="drill")
    def run_drill(scenario: str, intensity: float = 1.0) -> str:
        calls.append(f"run_drill:{scenario}")
        return "ran"

    @tool(name="finish", description="finish")
    def finish() -> str:
        return "recorded"

    return [get_permit, run_drill, finish]


def test_repeated_undeclared_tool_requests_stop_the_agent_and_never_execute(env):
    calls: list[str] = []
    steps = iter([("switch_production", {"wave": "W1"})] * (MAX_TOOL_DENIALS + 2))
    trace = Trace("a3", "run-deny", None)
    agent = build_agent(ScriptedModel(lambda m: next(steps)), "a3-resilience-drill", _drill_tools(calls), Budget(5, 20, 100_000), trace)
    with pytest.raises(Exception) as excinfo:
        asyncio.run(agent.run("go"))
    assert stop_code(excinfo.value) == Reason.TOOL_DENIED.value
    assert calls == []
    assert sum(e["kind"] == "tool_denied" for e in trace.events) >= MAX_TOOL_DENIALS
    assert any(e["kind"] == "stopped" and e["reason"] == Reason.TOOL_DENIED.value for e in trace.events)


def test_trace_keeps_typed_arguments_but_digests_free_text_and_results(env):
    long_text = "Asset excerpt " + "A" * 400
    args = _safe_args({"scenario": "single_node", "intensity": 1.5, "claims": [{"text": long_text, "citations": [{"path": "src/LGWRMT02.cbl", "line": 5}]}]})
    assert args["scenario"] == "single_node" and args["intensity"] == 1.5
    assert args["claims"][0]["citations"] == [{"path": "src/LGWRMT02.cbl", "line": 5}]
    assert args["claims"][0]["text"]["chars"] == len(long_text) and long_text not in json.dumps(args)
    summary = _summarise(json.dumps({"status": "escalated", "rule_id": "RP-05", "body": "confidential " * 50}))
    assert summary["status"] == "escalated" and summary["rule_id"] == "RP-05" and "body" in summary["keys"]
    assert "confidential" not in json.dumps(summary) and len(summary["sha256"]) == 16

    calls: list[str] = []
    steps = iter([("get_permit", {}), "done"])
    trace = Trace("a3", "run-trace", None)
    asyncio.run(build_agent(ScriptedModel(lambda m: next(steps)), "a3-resilience-drill", _drill_tools(calls), Budget(5, 10, 100_000), trace).run("go"))
    event = next(e for e in trace.events if e["kind"] == "tool_call")
    assert event["result"]["status"] == "ok" and "xxxx" not in json.dumps(event)


class _ContentFilterError(Exception):
    code = "content_filter"


class APITimeoutError(Exception):
    pass


def test_stop_codes_map_safety_blocks_and_outages_to_stable_reasons():
    assert stop_code(_ContentFilterError("blocked")) == Reason.CONTENT_FILTERED.value
    wrapped = RuntimeError("chat failed")
    wrapped.__cause__ = APITimeoutError("timeout")
    assert stop_code(wrapped) == Reason.LLM_UNAVAILABLE.value
    assert stop_code(ValueError("other")) == "ValueError"


@pytest.mark.asyncio
async def test_model_client_has_bounded_timeout_and_retries(monkeypatch):
    import openai

    from factory.harness.config import load_bundle
    from factory.harness.models import AzureModel

    monkeypatch.setenv("AOAI_ENDPOINT", "https://example.invalid/")
    reset_settings_cache()
    observed = {}

    class Client:
        def __init__(self, **options):
            observed.update(options)
            self.responses = SimpleNamespace(create=self.create)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def create(self, **body):
            observed["request"] = body
            return SimpleNamespace(model_dump=lambda **kwargs: {"id": "r1", "model": "m", "status": "completed", "output": []})

    monkeypatch.setattr(openai, "AsyncOpenAI", Client)
    try:
        definition = load_bundle().agent("a1-understanding").model_copy(update={"llm_timeout_s": 12.0, "llm_max_retries": 1})
        await AzureModel().complete({"messages": []}, definition)
        assert observed["max_retries"] == 1 and observed["timeout"] == 12.0
        assert observed["base_url"] == "https://example.invalid/openai/v1/"
        assert observed["request"]["model"] == definition.model and observed["request"]["stream"] is False
        assert observed["request"]["store"] is False
    finally:
        reset_settings_cache()


def _definition(model):
    from factory.harness.config import load_bundle

    return load_bundle(model=model).agent("a2-conversion-testing")


CHAT_TOOL = {"type": "function", "function": {"name": "finish", "description": "d", "parameters": {"type": "object"}}}


def test_reasoning_is_requested_only_from_reasoning_models():
    from factory.harness.models import ResponsesAdapter

    chat = {"messages": [{"role": "user", "content": "x"}], "tools": [CHAT_TOOL], "temperature": 0, "top_p": 0.95, "presence_penalty": 0}
    new, old = (ResponsesAdapter().request(chat, _definition(m)) for m in ("gpt-6-luna", "gpt-4.1-mini"))
    assert new["reasoning"] == {"effort": "medium"} and "temperature" not in new and "top_p" not in new
    assert old["temperature"] == 0 and "reasoning" not in old and "include" not in old
    # Responses would otherwise switch the SDK's tools to strict schemas.
    assert new["tools"] == [{"type": "function", "strict": False, "name": "finish", "description": "d", "parameters": {"type": "object"}}]


def test_encrypted_reasoning_returns_with_its_call_but_masked_text_does_not_come_back():
    from factory.harness.models import ResponsesAdapter

    adapter = ResponsesAdapter()
    turn = {
        "id": "r1",
        "model": "m",
        "status": "completed",
        "output": [
            {"type": "reasoning", "id": "rs1", "summary": [], "encrypted_content": "sealed"},
            {"type": "message", "phase": "commentary", "content": [{"type": "output_text", "text": "secret"}]},
            {"type": "function_call", "id": "fc1", "call_id": "c1", "name": "finish", "arguments": "{}"},
        ],
        "usage": {"input_tokens": 3, "output_tokens": 4, "total_tokens": 7},
    }
    chat = adapter.response(turn)
    assert chat["usage"] == {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}
    message = {**chat["choices"][0]["message"], "content": "[masked]"}
    history = {"messages": [{"role": "user", "content": "x"}, message, {"role": "tool", "tool_call_id": "c1", "content": "ok"}]}
    assert adapter.request(history, _definition("gpt-6-luna"))["input"][1:] == [
        {"type": "reasoning", "summary": [], "encrypted_content": "sealed"},
        {"role": "assistant", "content": "[masked]", "phase": "commentary"},
        {"type": "function_call", "call_id": "c1", "name": "finish", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "c1", "output": "ok"},
    ]


@pytest.mark.parametrize(
    ("turn", "reason"),
    [
        ({"status": "incomplete", "incomplete_details": {"reason": "content_filter"}}, Reason.CONTENT_FILTERED.value),
        ({"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}, "ResponseIncomplete"),
        ({"status": "failed", "error": {"code": "server_error"}}, "ResponseIncomplete"),
        ({"status": "completed", "output": [{"type": "web_search_call"}]}, "ResponseIncomplete"),
    ],
)
def test_an_unusable_model_answer_stops_the_agent(turn, reason):
    from factory.harness.models import ModelResponseError, ResponsesAdapter

    with pytest.raises(ModelResponseError) as caught:
        ResponsesAdapter().response(turn)
    assert stop_code(caught.value) == reason


class _FakeQueue:
    def __init__(self) -> None:
        self.deleted: list[str] = []
        self.updated: list[tuple[str, int]] = []

    def delete_message(self, msg) -> None:
        self.deleted.append(msg.id)

    def update_message(self, msg, visibility_timeout: int) -> None:
        self.updated.append((msg.id, visibility_timeout))


def _msg(run_id: str, dequeue_count: int = 1):
    return SimpleNamespace(id=f"m-{run_id}", content=json.dumps({"run_id": run_id}), dequeue_count=dequeue_count)


@pytest.mark.parametrize(("status", "expected"), [(RunStatus.COMPLETED, "done"), (RunStatus.WAITING_FOR_HUMAN, "done"), (RunStatus.RUNNING, "retry"), (RunStatus.QUEUED, "retry")])
def test_queue_message_is_deleted_only_when_the_run_settles(status, expected):
    from factory.cli import handle_queue_message

    q = _FakeQueue()
    assert handle_queue_message(q, _msg("r1"), "bank-a", lambda run_id: status) == expected
    assert (q.deleted == ["m-r1"]) == (expected == "done")
    assert (q.updated == [("m-r1", 900)]) == (expected == "retry")


def test_poison_message_fails_the_run_and_is_removed(env):
    from factory.cli import MAX_DEQUEUE, handle_queue_message
    from factory.contracts import RunRequest
    from factory.db import Run
    from factory.orchestrator import create_run
    from factory.runtime import bank_db

    db = bank_db("bank-a")
    run, _ = create_run(db, "bank-a", RunRequest(ai_mode="baseline", idempotency_key="poison"), "u", "u")
    q = _FakeQueue()

    def never(_: str) -> RunStatus:
        raise AssertionError("must not process a poison message")

    assert handle_queue_message(q, _msg(run.run_id, MAX_DEQUEUE + 1), "bank-a", never) == "dead-lettered"
    assert q.deleted == [f"m-{run.run_id}"]
    with db.session() as s:
        stored = s.get(Run, run.run_id)
        assert stored.status == RunStatus.FAILED.value and stored.reason == Reason.RETRY_LIMIT.value


def test_monitor_readiness_reflects_freshness(monkeypatch):
    import time

    from factory import cli
    from factory.web.common import add_common

    app = FastAPI()
    add_common(app, "fed-monitor", ready=cli.monitor_ready)
    client = TestClient(app)
    monkeypatch.setitem(cli.MONITOR_HEALTH, "last_ok", 0.0)
    assert client.get("/readyz").status_code == 503
    monkeypatch.setitem(cli.MONITOR_HEALTH, "last_ok", time.monotonic())
    assert client.get("/readyz").json()["status"] == "ready"
    monkeypatch.setitem(cli.MONITOR_HEALTH, "last_ok", time.monotonic() - 3600)
    assert client.get("/readyz").status_code == 503


def test_forwarded_headers_are_trusted_only_from_the_environment_subnet():
    from uvicorn.middleware.proxy_headers import _TrustedHosts

    from factory.config import Settings

    trusted = _TrustedHosts(Settings().forwarded_allow_ips)
    assert "10.60.1.20" in trusted and "203.0.113.9" not in trusted


def test_empty_opt_in_variables_keep_defaults(monkeypatch):
    """azd passes AGENT_HOST="" and DRILL_HOST="" (opt-in off) to hooks such as sign-kit.sh."""
    from factory.config import Settings

    for name in ("AGENT_HOST", "DRILL_HOST", "FACTORY_RUNTIME_POLICY"):
        monkeypatch.setenv(name, "")
    s = Settings()
    assert (s.agent_host, s.drill_host, s.factory_runtime_policy) == ("inprocess", "local", None)


@pytest.fixture(scope="module")
def spans():
    from opentelemetry import trace as otel_trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    provider = otel_trace.get_tracer_provider()
    if not isinstance(provider, TracerProvider):
        provider = TracerProvider()
        otel_trace.set_tracer_provider(provider)
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return exporter


def test_run_and_step_spans_correlate_agent_work(env, spans):
    from factory.eval import harness

    spans.clear()
    run_id = harness._run("bank-a", "gw-a-2.1", harness._permit("bank-a"))
    finished = spans.get_finished_spans()
    roots = [s for s in finished if s.name == "factory.run" and (s.attributes or {}).get("factory.run_id") == run_id]
    assert {s.attributes["factory.run.status"] for s in roots} == {"WaitingForHuman", "Completed"}
    steps = [s for s in finished if s.name.startswith("factory.step ") and (s.attributes or {}).get("factory.run_id") == run_id]
    assert {s.attributes["factory.step"] for s in steps} >= {"preflight", "a2_mandatory", "finalize"}
    assert all(s.parent is not None and s.parent.span_id in {r.context.span_id for r in roots} for s in steps)
