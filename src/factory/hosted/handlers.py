"""Host side of a Foundry hosted agent (ADR-I08): one container image serves A1, A2 or A5 for one bank.

The handler refuses anything outside its registration before a model is called: a role other than the one this agent
version serves, another bank, a host the charter does not allow, or a prompt, runtime-policy or kit version that differs
from the calling worker's. Inside, the same ``build_agent`` path applies the charter, budgets, tool guard and (when on)
the runtime policy. The output is a draft for the worker, which re-runs every deterministic check before committing.
No signing keys, state stores or approval routes exist in this process.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from pydantic import ValidationError

from factory import obs
from factory.config import get_settings
from factory.contracts import Reason
from factory.governance import CharterViolation, require_host
from factory.harness.config import HarnessConfigError, load_bundle
from factory.harness.models import AzureModel
from factory.harness.runtime import Budget, Trace
from factory.hosted.contract import HOSTED_SCHEMA, HostedInvocation, HostedResult
from factory.policy import PolicyError

ALLOWED_ASSET_SETS = {"legacy-gateway"}
ALLOWED_A2_MODES = {"agent", "hybrid"}


@lru_cache(maxsize=1)
def _kit_digest() -> str | None:
    # The worker verified the publisher; the hosted agent proves it holds exactly the same kit content.
    from factory.kit.manifest import kit_content_digest

    return kit_content_digest(get_settings().kit_dir)


def _host_info() -> dict[str, str]:
    keys = {"agent_name": "FOUNDRY_AGENT_NAME", "agent_version": "FOUNDRY_AGENT_VERSION", "session_id": "FOUNDRY_AGENT_SESSION_ID"}
    return {k: os.environ[v][:128] for k, v in keys.items() if os.environ.get(v)}


def _refused(payload: dict[str, Any], reason: str) -> dict[str, Any]:
    obs.event("security.denied", action="hosted.invoke", role=str(payload.get("role", ""))[:40], run_id=str(payload.get("run_id", ""))[:64], reason=reason)
    return {
        "schema_version": HOSTED_SCHEMA,
        "role": payload.get("role"),
        "run_id": payload.get("run_id"),
        "bank_id": payload.get("bank_id"),
        "status": "refused",
        "reason": reason,
        "prompt_version": payload.get("prompt_version"),
        "harness_sha256": payload.get("harness_sha256", ""),
        "policy_sha256": payload.get("policy_sha256"),
        "host": _host_info(),
    }


async def handle(payload: dict[str, Any], client_factory: Callable[[str | None], Any] | None = None) -> dict[str, Any]:
    s = get_settings()
    try:
        inv = HostedInvocation.model_validate(payload)
    except ValidationError:
        return _refused(payload, "InvalidInvocation")
    if s.hosted_agent_role and inv.role != s.hosted_agent_role:
        return _refused(payload, "RoleMismatch")
    if inv.bank_id != s.bank_id:
        return _refused(payload, Reason.SCOPE_DENIED.value)
    try:
        require_host(inv.role, "foundry-hosted")
        bundle = load_bundle(inv.bank_id, model=inv.model_override)
        policy = bundle.policy()
    except CharterViolation:
        return _refused(payload, Reason.TOOL_DENIED.value)
    except (PolicyError, HarnessConfigError):
        return _refused(payload, Reason.BLOCKED_CONFIGURATION.value)
    if inv.harness_sha256 != bundle.sha256:
        return _refused(payload, "HarnessMismatch")
    if inv.prompt_version != bundle.prompt_version:
        return _refused(payload, "PromptVersionMismatch")
    definition = bundle.agent(inv.role)
    if inv.model != definition.model or inv.allowed_tools != list(definition.tools):
        return _refused(payload, "CapabilityMismatch")
    if inv.policy_sha256 != (policy.digest if policy else None):
        return _refused(payload, "PolicyMismatch")
    if inv.role == "a2-conversion-testing" and (_kit_digest() is None or inv.inputs.get("kit_digest") != _kit_digest()):
        return _refused(payload, Reason.KIT_REJECTED.value)

    budget = Budget(inv.budget.max_plans, inv.budget.max_llm_calls, inv.budget.max_tokens)
    trace = Trace(inv.role.split("-")[0], inv.run_id, inv.model, bundle=bundle)
    client = client_factory(inv.model) if client_factory is not None else AzureModel()
    with obs.tracer.start_as_current_span(f"factory.hosted {inv.role}", attributes={"factory.run_id": inv.run_id, "factory.bank_id": inv.bank_id, "factory.agent.host": "foundry-hosted"}):
        try:
            output = await _dispatch(inv, client, budget, trace)
        except (KeyError, TypeError, ValueError) as exc:
            return _refused(payload, f"InvalidInputs:{type(exc).__name__}")
    obs.event("hosted.invocation_done", role=inv.role, run_id=inv.run_id, llm_calls=budget.llm_calls, tokens=budget.tokens)
    return HostedResult(
        role=inv.role,
        run_id=inv.run_id,
        bank_id=inv.bank_id,
        harness_sha256=bundle.sha256,
        status="ok",
        output=output,
        trace=trace.events,
        budget=budget.snapshot(),
        prompt_version=bundle.prompt_version,
        policy_sha256=inv.policy_sha256,
        host=_host_info(),
    ).model_dump(mode="json")


async def _dispatch(inv: HostedInvocation, client: Any, budget: Budget, trace: Trace) -> dict[str, Any]:
    s = get_settings()
    if inv.role == "a1-understanding":
        from factory.agents.a1_understanding import AssetIndex, deterministic_layer, draft_llm_claims

        asset_set = str(inv.inputs["asset_set"])
        if asset_set not in ALLOWED_ASSET_SETS:
            raise ValueError("asset set not allowed")
        idx = AssetIndex.load(s.synthetic_dir / asset_set)
        graph, _ = deterministic_layer(idx, trace)
        claims, stop = await draft_llm_claims(idx, graph, client, budget, trace)
        return {"claims": claims, "stop_reason": stop}
    if inv.role == "a2-conversion-testing":
        from factory.agents.a2_testing import run_a2
        from factory.oracle.client import oracle_client
        from factory.runtime import bank_profile

        mode = str(inv.inputs["mode"])
        if mode not in ALLOWED_A2_MODES:
            raise ValueError("mode not allowed")
        mandatory = dict(inv.inputs["mandatory"])
        risks = [str(r)[:300] for r in inv.inputs.get("risks", [])][:50]
        # The oracle is called under this agent's own Entra identity; the worker replays every plan regardless.
        res = await run_a2(s.kit_dir, bank_profile(inv.bank_id), str(inv.inputs["build"]), oracle_client(inv.bank_id), mandatory, risks, client, mode, budget, trace)
        return {k: res[k] for k in ("mode", "stop_reason", "plans", "finish", "escalations", "probe_results")}
    from factory.agents.a5_evidence import draft_narrative

    data, status = await draft_narrative(client, dict(inv.inputs["facts"]), [str(a) for a in inv.inputs["artifact_ids"]][:50], budget, trace)
    return {"draft": data, "status": status}
