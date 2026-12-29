"""Worker side of the hosted-agent boundary (ADR-I08).

The bank worker remains the deterministic orchestrator: it owns state, leases, budgets, signing and commits. With
``AGENT_HOST=foundry-hosted`` it calls the bank's Foundry hosted agents for the model-driven part of A1, A2 and A5,
authenticating with its own managed identity (Azure AI User on this bank's project only). A result that fails
``validate_result`` or the transport is recorded as ``HostedAgentFailed`` and the step continues fail-closed (no
model output, deterministic layer only); nothing a hosted agent returns is committed without re-verification.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx
from opentelemetry import propagate

from factory import obs
from factory.config import get_settings
from factory.contracts import Reason
from factory.harness.config import HarnessConfigError
from factory.harness.runtime import Budget, Trace
from factory.hosted.contract import BudgetLimits, HostedInvocation, HostedResult, validate_result

AI_SCOPE = "https://ai.azure.com/.default"  # Entra audience of Foundry project endpoints


class HostedAgentError(RuntimeError):
    pass


def _default_token() -> str:
    from factory.runtime import credential

    return credential().get_token(AI_SCOPE).token


class HostedAgentRunner:
    def __init__(self, bank_id: str, *, endpoint: str | None = None, transport: httpx.AsyncBaseTransport | None = None, token_provider: Callable[[], str] | None = None) -> None:
        s = get_settings()
        self.bank_id = bank_id
        self.endpoint = (endpoint or s.foundry_project_endpoint or "").rstrip("/")
        self.api_version = s.foundry_agent_api_version
        self.timeout = s.hosted_agent_timeout_s
        self.transport = transport
        self.token_provider = token_provider or _default_token

    def url(self, role: str) -> str:
        # Agent names equal the charter runtime names; each bank has its own Foundry project (and endpoint).
        return f"{self.endpoint}/agents/{role}/endpoint/protocols/invocations?api-version={self.api_version}"

    async def invoke(self, inv: HostedInvocation) -> HostedResult:
        if not self.endpoint:
            raise HostedAgentError(Reason.BLOCKED_CONFIGURATION.value)
        headers = {"Authorization": f"Bearer {self.token_provider()}", "x-client-run-id": inv.run_id, "x-client-bank-id": inv.bank_id}
        propagate.inject(headers)  # traceparent: the hosted agent's spans join this run's trace
        async with httpx.AsyncClient(transport=self.transport, timeout=self.timeout) as client:
            response = await client.post(self.url(inv.role), json=inv.model_dump(mode="json"), headers=headers)
        if response.status_code != 200:
            raise HostedAgentError(f"http_{response.status_code}")
        try:
            result = HostedResult.model_validate(response.json())
        except ValueError as exc:
            raise HostedAgentError("invalid_result") from exc
        problems = validate_result(inv, result)
        if problems:
            raise HostedAgentError(";".join(problems)[:300])
        return result


async def invoke_hosted(
    runner: HostedAgentRunner,
    role: str,
    *,
    run_id: str,
    bank_id: str,
    model: str | None,
    budget: Budget,
    trace: Trace,
    inputs: dict[str, Any],
    policy_sha256: str | None,
) -> HostedResult | None:
    """Invoke, validate, charge the run budget and merge the hosted trace. None means the step must fail closed."""
    bundle = trace.bundle
    if bundle is None:
        raise HarnessConfigError("hosted invocation requires a pinned run bundle")
    inv = HostedInvocation(
        role=role,  # type: ignore[arg-type]
        run_id=run_id,
        bank_id=bank_id,
        model=model,
        model_override=bundle.model_override,
        harness_sha256=bundle.sha256,
        allowed_tools=list(bundle.agent(role).tools),
        budget=BudgetLimits(max_plans=budget.max_plans, max_llm_calls=budget.max_llm_calls, max_tokens=budget.max_tokens),
        prompt_version=bundle.prompt_version,
        policy_sha256=policy_sha256,
        inputs=inputs,
    )
    # A lost reply cannot prove zero usage. Reserve the grant before handing control to the host.
    budget.plans, budget.llm_calls, budget.tokens = budget.max_plans, budget.max_llm_calls, budget.max_tokens
    budget.persist()
    start = time.perf_counter()
    with obs.tracer.start_as_current_span(f"factory.hosted.invoke {role}", attributes={"factory.run_id": run_id, "factory.bank_id": bank_id, "factory.agent.host": "foundry-hosted"}) as span:
        try:
            result = await runner.invoke(inv)
        except (HostedAgentError, httpx.HTTPError) as exc:
            detail = str(exc)[:200] if isinstance(exc, HostedAgentError) else type(exc).__name__
            span.set_attribute("factory.hosted.outcome", "failed")
            trace.add("hosted_failed", role=role, reason=Reason.HOSTED_AGENT_FAILED.value, detail=detail)
            budget.exhausted = "hosted_usage_unknown"
            obs.event("security.denied", action="hosted.result", role=trace.role, run_id=run_id, reason=Reason.HOSTED_AGENT_FAILED.value, detail=detail)
            return None
        span.set_attribute("factory.hosted.outcome", "ok")
    snap = result.budget
    for key in ("plans", "llm_calls", "tokens", "input_tokens", "output_tokens"):
        setattr(budget, key, int(snap.get(key, 0) or 0))
    budget.exhausted = snap.get("exhausted")
    budget.persist()
    for event in result.trace:
        trace.add(str(event.get("kind", "hosted_event")), **{k: v for k, v in event.items() if k not in ("seq", "t", "kind", "host")}, host="foundry-hosted")
    trace.add("hosted_invocation", role=role, ms=round((time.perf_counter() - start) * 1000, 1), **{f"host_{k}": v for k, v in result.host.items()})
    return result
