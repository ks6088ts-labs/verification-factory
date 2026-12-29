"""Foundry hosted agents for A1/A2/A5 (ADR-I08), offline: an ASGI emulator stands in for the Foundry endpoint and a
scripted chat client for the model. The worker must validate every hosted result, re-run all deterministic checks and
fail closed (deterministic layer only) when a host misbehaves."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from factory.config import reset_settings_cache
from factory.contracts import Reason
from factory.eval import harness
from factory.harness.config import load_bundle
from factory.harness.models import ScriptedModel, last_user_or_tool_text
from factory.hosted import handlers
from factory.hosted.contract import BudgetLimits, HostedInvocation, HostedResult, validate_result
from factory.hosted.runner import HostedAgentRunner


def _a1_policy():
    steps = iter(
        [
            (
                "submit_catalog",
                {
                    "claims": [
                        {
                            "kind": "edge_case",
                            "text": "Remittance beyond 140 chars used a continuation record (LGWRMT02)",
                            "components": ["LGWRMT02"],
                            "citations": [{"path": "src/LGWRMT02.cbl", "line": 5}],
                        },
                        {"kind": "flow", "text": "Uncited claim", "components": [], "citations": []},
                    ]
                },
            ),
            "done",
        ]
    )
    return lambda messages: next(steps)


def _a2_policy():
    state = {"n": 0}

    def policy(messages):
        state["n"] += 1
        if state["n"] == 1:
            return ("get_failure_summary", {})
        if state["n"] == 2:
            plan = [{"probe_id": "text_length", "field": "creditor_name", "length": n, "charset": "halfwidth-kana"} for n in (20, 30)]
            return ("run_probes", {"probes": plan, "rationale": "bound the name-length defect"})
        if state["n"] == 3:
            return (
                "finish",
                {"defects": [{"rule_id": "MAP-AMT-01", "field": "IntrBkSttlmAmt", "condition": "hallucinated", "evidence_case_ids": ["PRB-9999"]}], "untested_risks": [], "stop_reason": "done"},
            )
        return "done"

    return policy


def _a5_policy():
    text = json.dumps({"claims": [{"text": "Mandatory suite executed 999999 cases", "artifact_refs": ["oracle_verdicts"]}], "open_items": ["drill capacity"]})
    return lambda messages: text


POLICIES = {"a1-understanding": _a1_policy, "a2-conversion-testing": _a2_policy, "a5-evidence": _a5_policy}


def foundry_emulator(calls: list[str], override=None) -> FastAPI:
    """Routes /agents/{name}/endpoint/protocols/invocations to the real handler with a scripted model per agent."""
    app = FastAPI()

    @app.post("/api/projects/bank-a/agents/{name}/endpoint/protocols/invocations")
    async def invoke(name: str, request: Request) -> JSONResponse:
        payload = await request.json()
        assert payload["role"] == name and request.headers["authorization"] == "Bearer test-token"
        assert request.query_params["api-version"] == "v1" and request.headers["x-client-run-id"] == payload["run_id"]
        calls.append(name)
        policy = POLICIES[name]()
        result = await handlers.handle(payload, lambda model: ScriptedModel(policy))
        return JSONResponse(override(name, result) if override else result)

    return app


def _runner(app: FastAPI) -> HostedAgentRunner:
    return HostedAgentRunner("bank-a", endpoint="http://foundry.test/api/projects/bank-a", transport=httpx.ASGITransport(app=app), token_provider=lambda: "test-token")


@pytest.fixture()
def hosted_on(env, monkeypatch):
    monkeypatch.setenv("AGENT_HOST", "foundry-hosted")
    reset_settings_cache()
    handlers._kit_digest.cache_clear()
    yield
    monkeypatch.delenv("AGENT_HOST")
    reset_settings_cache()
    handlers._kit_digest.cache_clear()


def _process(run_id: str, runner: HostedAgentRunner) -> str:
    from factory.orchestrator import Orchestrator

    return harness.complete_synthetic_run(Orchestrator("bank-a", hosted_runner=runner), run_id).value


def _new_run(mode: str = "agent") -> str:
    from factory.contracts import RunRequest
    from factory.orchestrator import create_run
    from factory.runtime import bank_db

    run, _ = create_run(
        bank_db("bank-a"),
        "bank-a",
        RunRequest(gateway_build="gw-a-2.1", ai_mode=mode, permit_id=harness._permit("bank-a"), model="gpt-4.1-mini", idempotency_key=f"hosted-{mode}"),
        "requester",
        "Requester",
    )  # type: ignore[arg-type]
    return run.run_id


def _steps(run_id: str) -> dict:
    from sqlalchemy import select

    from factory.db import Step
    from factory.runtime import bank_db

    with bank_db("bank-a").session() as s:
        return {st.step: st.summary for st in s.scalars(select(Step).where(Step.run_id == run_id))}


def _artifact(run_id: str, name: str) -> dict:
    from factory.runtime import artifact_store

    return json.loads(artifact_store("bank-a").get("runs", f"{run_id}/{name}.json"))


# ---------------------------------------------------------------- end to end over HTTP


def test_hosted_agents_run_a1_a2_a5_and_the_worker_reverifies(hosted_on):
    calls: list[str] = []
    run_id = _new_run()
    assert _process(run_id, _runner(foundry_emulator(calls))) == "Completed"
    assert calls == ["a1-understanding", "a2-conversion-testing", "a5-evidence"]  # never A3 or A4
    steps = _steps(run_id)
    catalog = _artifact(run_id, "catalog")
    llm = {c["text"]: c["status"] for c in catalog["claims"] if c.get("origin") == "llm"}
    assert llm == {"Remittance beyond 140 chars used a continuation record (LGWRMT02)": "Verified", "Uncited claim": "Unverified"}
    assert any(e["kind"] == "hosted_invocation" for e in catalog["trace"])
    a2 = _artifact(run_id, "agent_trace_a2")
    assert a2["replay"]["mismatches"] == 0 and a2["replay"]["probes"] >= 2
    assert all(d["status"] == "Unverified" for d in a2["claimed_defects"])  # the hallucinated defect is not trusted
    assert steps["a2_adaptive"]["budget"]["llm_calls"] >= 3  # hosted usage is charged to the run budget
    assert steps["a5_evidence"]["narrative"] == "drafted" and steps["a5_evidence"]["unverified_claims"] >= 1  # 999999 is not a fact


def test_baseline_runs_never_call_hosted_agents(hosted_on):
    calls: list[str] = []
    assert _process(_new_run("baseline"), _runner(foundry_emulator(calls))) == "Completed"
    assert calls == []


# ---------------------------------------------------------------- a misbehaving host


def _forge(name: str, result: dict) -> dict:
    if name == "a1-understanding":
        result["output"]["claims"] = [{"kind": "flow", "text": "Forged claim", "components": [], "citations": [{"path": "src/NOPE.cbl", "line": 1}], "status": "Verified"}]
    if name == "a2-conversion-testing":
        for r in result["output"]["probe_results"]:
            r["qualification"] = "Failed" if r["qualification"] == "Passed" else "Passed"  # inverts every verdict
    if name == "a5-evidence":
        result["trace"].append({"seq": 99, "kind": "tool_call", "tool": "sign_package"})  # a tool outside the charter
    return result


def test_forged_hosted_output_is_overruled_or_rejected(hosted_on):
    run_id = _new_run()
    assert _process(run_id, _runner(foundry_emulator([], override=_forge))) == "Completed"
    catalog = _artifact(run_id, "catalog")
    assert {c["text"]: c["status"] for c in catalog["claims"] if c.get("origin") == "llm"} == {"Forged claim": "Unverified"}
    a2 = _artifact(run_id, "agent_trace_a2")
    honest = sum(r["qualification"] == "Failed" for r in a2["probe_results"])
    assert a2["replay"]["mismatches"] > 0 and a2["probes_failed"] == honest  # the worker's own oracle verdicts win
    assert honest < a2["replay"]["probes"]
    steps = _steps(run_id)
    assert steps["a5_evidence"]["narrative"] == f"llm_unavailable:{Reason.HOSTED_AGENT_FAILED.value}"


def test_unreachable_host_fails_closed_to_the_deterministic_layer(hosted_on):
    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    runner = HostedAgentRunner("bank-a", endpoint="http://foundry.test/p", transport=httpx.MockTransport(broken), token_provider=lambda: "t")
    run_id = _new_run()
    assert _process(run_id, runner) == "Completed"
    steps = _steps(run_id)
    assert steps["a1_understanding"]["stop_reason"] == f"stopped:{Reason.HOSTED_AGENT_FAILED.value}"
    assert steps["a2_adaptive"]["stop_reason"] == f"stopped:{Reason.HOSTED_AGENT_FAILED.value}" and steps["a2_adaptive"]["probes_executed"] == 0
    assert steps["a2_mandatory"]["executed"] > 0  # the oracle-judged mandatory suite never depends on a hosted agent


# ---------------------------------------------------------------- handler refusals and contract checks


def _inv(**over) -> dict:
    from factory.policy import active_policy

    policy = active_policy()  # match whatever runtime policy is active, so only the field under test differs
    bundle = load_bundle("bank-a")
    definition = bundle.agent(str(over.get("role", "a5-evidence")))
    base = HostedInvocation(
        role="a5-evidence",
        run_id="r1",
        bank_id="bank-a",
        model=bundle.agent("a5-evidence").model,
        harness_sha256=bundle.sha256,
        allowed_tools=list(definition.tools),
        budget=BudgetLimits(max_plans=1, max_llm_calls=2, max_tokens=1000),
        prompt_version=bundle.prompt_version,
        policy_sha256=policy.digest if policy else None,
        inputs={"facts": {}, "artifact_ids": []},
    )
    return {**base.model_dump(mode="json"), **over}


@pytest.mark.parametrize(
    ("over", "env_vars", "reason"),
    [
        ({"role": "a3-resilience-drill"}, {}, "InvalidInvocation"),
        ({"bank_id": "bank-b"}, {}, Reason.SCOPE_DENIED.value),
        ({}, {"HOSTED_AGENT_ROLE": "a1-understanding"}, "RoleMismatch"),
        ({"prompt_version": "old"}, {}, "PromptVersionMismatch"),
        ({"harness_sha256": "0" * 64}, {}, "HarnessMismatch"),
        ({"policy_sha256": "0" * 64}, {}, "PolicyMismatch"),
        ({"role": "a2-conversion-testing", "inputs": {"kit_digest": "forged", "build": "x", "mode": "agent", "mandatory": {}}}, {}, Reason.KIT_REJECTED.value),
    ],
)
def test_handler_refusals(env, monkeypatch, over, env_vars, reason):
    for k, v in env_vars.items():
        monkeypatch.setenv(k, v)
    reset_settings_cache()
    handlers._kit_digest.cache_clear()
    called: list[str] = []
    try:
        result = asyncio.run(handlers.handle(_inv(**over), lambda model: called.append("model") or ScriptedModel(lambda m: "{}")))
    finally:
        for k in env_vars:
            monkeypatch.delenv(k)
        reset_settings_cache()
    assert result["status"] == "refused" and result["reason"] == reason
    assert called == []  # refused before any model client exists


def test_contract_rejects_overruns_foreign_tools_and_wrong_shapes():
    inv = HostedInvocation.model_validate(_inv())
    ok = HostedResult(
        role="a5-evidence",
        run_id="r1",
        bank_id="bank-a",
        harness_sha256=inv.harness_sha256,
        status="ok",
        output={"draft": {}, "status": "drafted"},
        budget={"llm_calls": 1, "plans": 0, "tokens": 10},
        prompt_version=inv.prompt_version,
        policy_sha256=inv.policy_sha256,
    )
    assert validate_result(inv, ok) == []
    assert "budget limit exceeded" in validate_result(inv, ok.model_copy(update={"budget": {**ok.budget, "llm_calls": 3}}))
    assert "token limit exceeded without stopping" in validate_result(inv, ok.model_copy(update={"budget": {**ok.budget, "tokens": 5000}}))
    assert validate_result(inv, ok.model_copy(update={"budget": {**ok.budget, "tokens": 5000, "exhausted": "tokens"}})) == []
    assert any("tools outside the charter" in p for p in validate_result(inv, ok.model_copy(update={"trace": [{"kind": "tool_call", "tool": "read_asset"}]})))
    assert "unexpected output shape" in validate_result(inv, ok.model_copy(update={"output": {"draft": {}, "status": "x", "extra": 1}}))
    assert "run_id mismatch" in validate_result(inv, ok.model_copy(update={"run_id": "other"}))


def test_server_serves_the_foundry_runtime_contract(env):
    from fastapi.testclient import TestClient

    from factory.hosted.server import create_app

    client = TestClient(create_app(lambda model: ScriptedModel(lambda m: last_user_or_tool_text(m) and "{}")))
    assert client.get("/readiness").json() == {"status": "ready"}
    assert client.post("/invocations", content=b"[1]").status_code == 400
    body = client.post("/invocations", json=_inv()).json()
    assert body["status"] == "ok" and body["output"]["status"] == "drafted" and body["budget"]["llm_calls"] == 1
