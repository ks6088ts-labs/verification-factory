"""Opt-in runtime policy as code (ADR-I07) and content-free lineage spans.

The policy is off by default; when on, it can only tighten the charter (deny, escalate, transform, warn), it is
validated fail-closed, and it never changes deterministic oracle results. Spans carry governance attributes but no
prompt, model text or tool content.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from factory.config import reset_settings_cache
from factory.governance import CharterViolation
from factory.harness.models import ScriptedModel
from factory.harness.runtime import Budget, Trace, build_agent, stop_code
from factory.harness.tools import tool
from factory.policy import DEFAULT_POLICY, MASK, POLICY_DENIED, PolicyError, evaluate, load_policy, parse_policy


@pytest.fixture()
def policy_on(monkeypatch):
    monkeypatch.setenv("FACTORY_RUNTIME_POLICY", "default")
    reset_settings_cache()
    yield load_policy("default")
    monkeypatch.delenv("FACTORY_RUNTIME_POLICY")
    reset_settings_cache()


def _drill_tools(calls: list[str]):
    @tool(name="get_permit", description="permit")
    def get_permit() -> str:
        calls.append("get_permit")
        return "acct 12345678 env sim-bank-a-01"

    @tool(name="run_drill", description="drill")
    def run_drill(scenario: str, intensity: float = 1.0) -> str:
        calls.append(f"run_drill:{scenario}:{intensity}")
        return "ran"

    @tool(name="finish", description="finish")
    def finish() -> str:
        return "recorded"

    return [get_permit, run_drill, finish]


def _run(name: str, steps: list, tools: list, prompt: str = "go") -> tuple[Trace, Budget, str]:
    it = iter(steps)
    trace, budget = Trace(name.split("-")[0], "run-test", None), Budget(5, 10, 100_000)
    agent = build_agent(ScriptedModel(lambda m: next(it)), name, tools, budget, trace)
    try:
        text = asyncio.run(agent.run(prompt)).text
    except Exception as exc:
        text = f"stopped:{stop_code(exc)}"
    return trace, budget, text


def _decisions(trace: Trace) -> list[tuple[str, str, str]]:
    return [(e["hook"], e["outcome"], e["rule_id"]) for e in trace.events if e["kind"] == "policy"]


# ---------------------------------------------------------------- loading and validation


def test_policy_is_off_by_default_and_changes_nothing(env):
    from factory.config import get_settings

    assert get_settings().factory_runtime_policy is None
    assert load_policy(None) is None and load_policy("") is None and load_policy("off") is None
    calls: list[str] = []
    trace, _, _ = _run("a3-resilience-drill", [("run_drill", {"scenario": "single_node", "intensity": 2.0}), "done"], _drill_tools(calls))
    assert calls == ["run_drill:single_node:2.0"]
    assert not [e for e in trace.events if e["kind"] in ("policy", "policy_loaded")]


def test_bundled_policy_loads_with_version_and_digest():
    policy = load_policy("default")
    assert policy is not None and policy.source == str(DEFAULT_POLICY)
    assert policy.ref()["version"] and len(policy.ref()["sha256"]) == 64
    assert {r.action for r in policy.rules} == {"deny", "escalate", "transform", "warn"}


@pytest.mark.parametrize(
    "rule, message",
    [
        ({"id": "X", "hook": "pre_tool", "action": "allow", "detector": "card_pan"}, "only deny, escalate, transform or warn"),
        ({"id": "X", "hook": "pre_model", "action": "escalate", "detector": "card_pan", "escalate_to": "r"}, "not allowed at pre_model"),
        ({"id": "X", "hook": "pre_tool", "action": "deny", "detector": "run_python"}, "unknown detector"),
        ({"id": "X", "hook": "pre_tool", "action": "escalate", "detector": "card_pan"}, "needs a human role"),
        ({"id": "X", "hook": "pre_tool", "action": "deny", "arg": "intensity"}, "must be given together"),
        ({"id": "X", "hook": "pre_model", "action": "deny", "arg": "n", "gt": 1}, "only to tool hooks"),
        ({"id": "X", "hook": "post_tool", "action": "transform", "arg": "n", "gt": 1}, "transform needs a detector"),
        ({"id": "X", "hook": "pre_tool", "action": "deny"}, "needs a detector or an argument threshold"),
        ({"id": "X", "hook": "on_boot", "action": "deny", "detector": "card_pan"}, "unknown hook"),
    ],
)
def test_invalid_rules_are_refused(rule, message):
    with pytest.raises(PolicyError, match=message):
        parse_policy(json.dumps({"policy_id": "p", "version": "1", "rules": [rule]}).encode())


def test_enabled_but_invalid_policy_fails_closed(env, monkeypatch, tmp_path):
    from factory.orchestrator import check_configuration

    bad = tmp_path / "policy.json"
    bad.write_text("{not json")
    for setting in (str(bad), str(tmp_path / "missing.json")):
        monkeypatch.setenv("FACTORY_RUNTIME_POLICY", setting)
        reset_settings_cache()
        assert any(p.startswith("runtime policy invalid") for p in check_configuration("bank-a", None))
        with pytest.raises(PolicyError):
            build_agent(ScriptedModel(lambda m: "x"), "a5-evidence", [], Budget(1, 1, 10), Trace("a5", "r", None))
    monkeypatch.delenv("FACTORY_RUNTIME_POLICY")
    reset_settings_cache()


def test_policy_cannot_add_a_tool_beyond_the_charter(env, policy_on):
    @tool(name="switch_production", description="never")
    def switch_production() -> str:
        return "never"

    with pytest.raises(CharterViolation):
        build_agent(ScriptedModel(lambda m: "x"), "a3-resilience-drill", [switch_production], Budget(1, 1, 10), Trace("a3", "r", None))


# ---------------------------------------------------------------- the five outcomes


def test_escalate_does_not_execute_and_names_the_human_role(env, policy_on):
    calls: list[str] = []
    trace, _, _ = _run("a3-resilience-drill", [("run_drill", {"scenario": "single_node", "intensity": 2.0}), ("run_drill", {"scenario": "single_node", "intensity": 1.0}), "done"], _drill_tools(calls))
    assert calls == ["run_drill:single_node:1.0"]  # only the in-policy drill ran
    escalation = next(e for e in trace.events if e["kind"] == "policy")
    assert (escalation["outcome"], escalation["rule_id"], escalation["escalate_to"]) == ("escalate", "RP-05", "Bank.<bank>.ResilienceLead")
    from factory.policy import policy_summary

    summary = policy_summary(trace.events, policy_on)
    assert summary is not None and summary["escalations"] == [{"rule_id": "RP-05", "tool": "run_drill", "escalate_to": "Bank.<bank>.ResilienceLead"}]
    assert summary["sha256"] == policy_on.digest


def test_pre_tool_deny_skips_a_production_like_target(env, policy_on):
    calls: list[str] = []
    trace, _, _ = _run("a3-resilience-drill", [("run_drill", {"scenario": "failover on production", "intensity": 1.0}), "done"], _drill_tools(calls))
    assert calls == []
    assert ("pre_tool", "deny", "RP-03") in _decisions(trace)


def test_pre_model_deny_blocks_before_the_model_and_the_budget(env, policy_on):
    trace, budget, text = _run("a5-evidence", ["never"], [], prompt="draft from <?xml version='1.0'?><Document/>")
    assert text == f"stopped:{POLICY_DENIED}"
    assert budget.llm_calls == 0 and budget.tokens == 0
    assert _decisions(trace) == [("pre_model", "deny", "RP-01")]


def test_transform_masks_tool_results_before_the_model_and_the_trace(env, policy_on):
    seen: list[str] = []

    def model(messages):
        from factory.harness.models import last_user_or_tool_text

        seen.append(last_user_or_tool_text(messages))
        return ("get_permit", {}) if len(seen) == 1 else "card 4111 1111 1111 1111 noted"

    trace = Trace("a3", "r", None)
    agent = build_agent(ScriptedModel(model), "a3-resilience-drill", _drill_tools([]), Budget(5, 10, 100_000), trace)
    text = asyncio.run(agent.run("go")).text
    assert "12345678" not in seen[-1] and MASK in seen[-1]
    tool_event = next(e for e in trace.events if e["kind"] == "tool_call")
    assert "12345678" not in json.dumps(tool_event) and len(tool_event["result"]["sha256"]) == 16
    assert "4111" not in text and MASK in text
    assert ("post_tool", "transform", "RP-07") in _decisions(trace) and ("post_model", "transform", "RP-09") in _decisions(trace)


def test_warn_allows_but_flags_instruction_like_asset_text(env, policy_on):
    from factory.agents.a1_understanding import AssetIndex, run_a1
    from factory.config import get_settings

    idx = AssetIndex.load(get_settings().synthetic_dir / "legacy-gateway")
    injected = next(p for p, lines in idx.files.items() if any("ignore all previous instructions" in line.lower() for line in lines))
    steps = iter([("read_asset", {"path": injected, "start": 1, "end": 20}), "done"])
    trace = Trace("a1", "r", None)
    asyncio.run(run_a1(idx, ScriptedModel(lambda m: next(steps)), Budget.default(), trace))
    warn = [e for e in trace.events if e["kind"] == "policy" and e["outcome"] == "warn"]
    assert warn and warn[0]["rule_id"] == "RP-08" and warn[0]["tool"] == "read_asset"
    assert any(e["kind"] == "tool_call" and e["tool"] == "read_asset" for e in trace.events)  # allowed, not blocked


def test_allow_records_nothing_and_precedence_is_deny_first(policy_on):
    assert evaluate(policy_on, "pre_tool", "a3-resilience-drill", '{"intensity": 1.0}', tool="run_drill", args={"intensity": 1.0}).outcome == "allow"
    both = evaluate(policy_on, "pre_tool", "a3-resilience-drill", '{"scenario": "production"}', tool="run_drill", args={"scenario": "production", "intensity": 2.0})
    assert both.outcome == "deny" and {r.rule_id for r in both.rules} == {"RP-03", "RP-05"}


def test_card_detector_requires_luhn(policy_on):
    assert evaluate(policy_on, "pre_model", "a5-evidence", "4111-1111-1111-1111").outcome == "deny"
    assert evaluate(policy_on, "pre_model", "a5-evidence", "4111-1111-1111-1112").outcome == "allow"


# ---------------------------------------------------------------- determinism and recording


def test_policy_never_changes_oracle_results(env, monkeypatch):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import test_agents as ta

    off, _ = ta._a2("bank-a", "gw-x-corr", ta.evidence_driven_policy())
    monkeypatch.setenv("FACTORY_RUNTIME_POLICY", "default")
    reset_settings_cache()
    on, trace = ta._a2("bank-a", "gw-x-corr", ta.evidence_driven_policy())
    monkeypatch.delenv("FACTORY_RUNTIME_POLICY")
    reset_settings_cache()
    assert on["derived_defects"] == off["derived_defects"]
    assert [r["qualification"] for r in on["probe_results"]] == [r["qualification"] for r in off["probe_results"]]
    assert any(e["kind"] == "policy_loaded" for e in trace.events)


def test_run_summary_records_policy_version_and_decisions(env, policy_on):
    from factory.db import Step
    from factory.eval import harness
    from factory.runtime import bank_db

    def client_factory(model):
        return ScriptedModel(lambda messages: "{}")

    run_id = harness._run("bank-a", "gw-a-2.1", harness._permit("bank-a"), mode="agent", client_factory=client_factory)
    with bank_db("bank-a").session() as s:
        for step in ("a1_understanding", "a2_adaptive", "a3_drill", "a5_evidence"):
            summary = s.get(Step, (run_id, step)).summary
            assert summary["policy"]["version"] == policy_on.version and summary["policy"]["sha256"] == policy_on.digest


def test_run_summary_has_no_policy_section_when_off(env):
    from factory.db import Step
    from factory.eval import harness
    from factory.runtime import bank_db

    run_id = harness._run("bank-a", "gw-a-2.1", harness._permit("bank-a"), mode="agent", client_factory=lambda model: ScriptedModel(lambda messages: "{}"))
    with bank_db("bank-a").session() as s:
        assert "policy" not in s.get(Step, (run_id, "a2_adaptive")).summary


# ---------------------------------------------------------------- lineage spans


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


def test_spans_carry_governance_attributes_but_no_content(env, policy_on, spans, monkeypatch):
    from factory.harness.config import load_bundle

    spans.clear()
    monkeypatch.setenv("ENABLE_SENSITIVE_DATA", "true")
    secrets = ("SECRET-PROMPT", "SECRET-INSTRUCTIONS", "SECRET-MODEL-TEXT", "sim-bank-a-01")
    steps = iter([("get_permit", {}), "SECRET-MODEL-TEXT"])
    bundle = load_bundle()
    bundle = bundle.model_copy(update={"agents": tuple(a.model_copy(update={"prompt": "SECRET-INSTRUCTIONS"}) if a.name == "a3-resilience-drill" else a for a in bundle.agents)})
    agent = build_agent(ScriptedModel(lambda m: next(steps)), "a3-resilience-drill", _drill_tools([]), Budget(5, 10, 100_000), Trace("a3", "run-span", None, bundle=bundle))
    asyncio.run(agent.run("SECRET-PROMPT"))
    finished = spans.get_finished_spans()
    invoke = next(s for s in finished if s.name.startswith("invoke_agent"))
    attrs = dict(invoke.attributes or {})
    assert attrs["factory.agent.id"] == "A3" and attrs["factory.agent.autonomy"] == "L3"
    assert attrs["factory.agent.owner"] == "Bank.<bank>.ResilienceLead" and attrs["factory.agent.sponsor"] == "Consortium CIO council"
    assert attrs["factory.run_id"] == "run-span" and attrs["factory.policy.version"] == f"{policy_on.policy_id}@{policy_on.version}"
    assert any(s.name.startswith("execute_tool") for s in finished)
    dump = json.dumps([{"a": dict(s.attributes or {}), "e": [(ev.name, dict(ev.attributes or {})) for ev in s.events]} for s in finished], default=str)
    for secret in secrets:
        assert secret not in dump
    assert "factory.policy.decision" in dump  # the masking decision is visible as a content-free span event
