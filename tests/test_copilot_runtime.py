from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from copilot import CopilotClient, StopError

from factory.config import get_settings, reset_settings_cache
from factory.harness.config import HarnessConfigError
from factory.harness.models import ScriptedModel
from factory.harness.runtime import Budget, HarnessStopped, Trace, build_agent


def _fail_shutdown(monkeypatch):
    stop = CopilotClient.stop

    async def failing_stop(client):
        await stop(client)
        raise ExceptionGroup("synthetic cleanup failure", [StopError("synthetic shutdown failure")])

    monkeypatch.setattr(CopilotClient, "stop", failing_stop)


@pytest.mark.asyncio
async def test_named_provider_preserves_wire_deployment_and_ignores_default_transport(env, harness_root, monkeypatch):
    profile = harness_root / "harness/profiles/bank-a.json"
    profile.write_text(json.dumps({"profile_id": "bank-a", "model": "synthetic/deployment"}))
    monkeypatch.setenv("COPILOT_SDK_DEFAULT_CONNECTION", "invalid-ambient-transport")
    requests = []

    class RecordingModel(ScriptedModel):
        async def complete(self, request, definition):
            requests.append(request)
            return await super().complete(request, definition)

    model = RecordingModel(lambda messages: "{}")
    response = await build_agent(model, "a5-evidence", [], Budget(1, 1, 1000), Trace("a5", "wire-model", None)).run({})
    assert response.text == "{}" and model.calls == 1
    assert requests[0]["model"] == "synthetic/deployment"


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["missing", "mismatched"])
async def test_unavailable_runtime_is_rejected_before_inference(env, monkeypatch, tmp_path, failure):
    if failure == "missing":
        monkeypatch.setenv("FACTORY_COPILOT_CLI", str(tmp_path / "missing-runtime"))
        reset_settings_cache()
    else:

        async def wrong_status(client):
            return SimpleNamespace(version="incompatible-runtime")

        monkeypatch.setattr(CopilotClient, "get_status", wrong_status)
    model = ScriptedModel(lambda messages: "{}")
    with pytest.raises(HarnessConfigError, match="runtime"):
        await build_agent(model, "a5-evidence", [], Budget(1, 1, 1000), Trace("a5", "runtime-mismatch", None)).run({})
    assert model.calls == 0
    assert not list((get_settings().bank_data_dir() / "copilot").glob("session-*"))


@pytest.mark.asyncio
@pytest.mark.parametrize("inference_fails", [False, True])
async def test_shutdown_error_is_reported_without_hiding_an_inference_failure(env, monkeypatch, caplog, inference_fails):
    _fail_shutdown(monkeypatch)
    caplog.set_level("INFO", logger="factory")
    model = ScriptedModel(lambda messages: {} if inference_fails else "{}")
    reason = "UsageIncomplete" if inference_fails else "RuntimeShutdownFailed"
    with pytest.raises(HarnessStopped, match=reason):
        await build_agent(model, "a5-evidence", [], Budget(1, 1, 1000), Trace("a5", "shutdown-error", None)).run({})
    assert "agent.shutdown_failed" in caplog.text
    assert not list((get_settings().bank_data_dir() / "copilot").glob("session-*"))


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [0, 1])
async def test_model_call_is_reserved_before_inference_and_never_exceeds_limit(env, limit):
    reservations = []
    budget = Budget(1, limit, 1000, on_update=lambda current: reservations.append((current.llm_calls, current.tokens)))

    def policy(messages):
        assert reservations[-1] == (1, 0)
        return "{}"

    model = ScriptedModel(policy)
    agent = build_agent(model, "a5-evidence", [], budget, Trace("a5", "reserved", None))
    if limit:
        assert (await agent.run({"synthetic": True})).text == "{}"
        assert reservations == [(1, 0), (1, 520)]
    else:
        with pytest.raises(HarnessStopped, match="BudgetExhausted"):
            await agent.run({"synthetic": True})
        assert reservations == []
    assert model.calls == limit


@pytest.mark.asyncio
async def test_missing_usage_reserves_remaining_budget_instead_of_assuming_zero(env):
    class MissingUsage(ScriptedModel):
        async def complete(self, request, definition):
            response = await super().complete(request, definition)
            del response["usage"]
            return response

    model = MissingUsage(lambda messages: "{}")
    budget = Budget(1, 3, 1000)
    trace = Trace("a5", "missing-usage", None)
    with pytest.raises(HarnessStopped, match="UsageIncomplete"):
        await build_agent(model, "a5-evidence", [], budget, trace).run({})
    assert model.calls == 1
    assert budget.exhausted == "usage_unknown" and budget.tokens == budget.max_tokens
    assert any(e["kind"] == "stopped" and e["reason"] == "UsageIncomplete" for e in trace.events)


@pytest.mark.asyncio
@pytest.mark.parametrize("shutdown_fails", [False, True])
async def test_cancelling_the_sdk_run_cancels_inference_and_removes_private_session_state(env, monkeypatch, shutdown_fails):
    if shutdown_fails:
        _fail_shutdown(monkeypatch)
    entered = asyncio.Event()
    cancelled = asyncio.Event()

    class WaitingModel:
        async def complete(self, request, definition):
            entered.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

    agent = build_agent(WaitingModel(), "a5-evidence", [], Budget(1, 2, 1000), Trace("a5", "cancelled", None))
    task = asyncio.create_task(agent.run({}))
    await asyncio.wait_for(entered.wait(), timeout=20)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert cancelled.is_set()
    assert not list((get_settings().bank_data_dir() / "copilot").glob("session-*"))
