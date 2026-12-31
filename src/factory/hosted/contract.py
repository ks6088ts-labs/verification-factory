"""Typed contract between the bank worker and its Foundry hosted agents (ADR-I08).

The worker sends a ``HostedInvocation`` and accepts a ``HostedResult`` only after ``validate_result`` passes: echoed
identifiers, prompt and policy versions, budget limits, the charter's tool allow-list and a role-specific output shape.
Even a valid result is never trusted for statuses: the worker re-runs every deterministic check (A1 citations, A2
probe replay against its own oracle, A5 artifact/number checks) before committing anything.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from factory.contracts import Model

HOSTED_SCHEMA = "factory.hosted/v2"
HostedRole = Literal["a1-understanding", "a2-conversion-testing", "a5-evidence"]
HOSTED_ROLES: tuple[str, ...] = ("a1-understanding", "a2-conversion-testing", "a5-evidence")
MAX_TRACE_EVENTS = 2000

# Keys each role must return (and nothing else).
OUTPUT_KEYS: dict[str, set[str]] = {
    "a1-understanding": {"claims", "stop_reason"},
    "a2-conversion-testing": {"mode", "stop_reason", "plans", "finish", "escalations", "probe_results"},
    "a5-evidence": {"draft", "status"},
}


class BudgetLimits(Model):
    max_plans: int = Field(ge=0)
    max_llm_calls: int = Field(ge=0)
    max_tokens: int = Field(ge=0)


class HostedInvocation(Model):
    schema_version: Literal["factory.hosted/v2"] = HOSTED_SCHEMA
    role: HostedRole
    run_id: str = Field(min_length=1, max_length=64)
    bank_id: str = Field(pattern=r"^bank-[a-z0-9-]{1,32}$")
    model: str | None = None
    model_override: str | None = None
    harness_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    allowed_tools: list[str]
    budget: BudgetLimits
    prompt_version: str
    policy_sha256: str | None = None
    inputs: dict[str, Any]


class HostedResult(Model):
    schema_version: Literal["factory.hosted/v2"] = HOSTED_SCHEMA
    role: HostedRole
    run_id: str
    bank_id: str
    harness_sha256: str
    status: Literal["ok", "refused"]
    reason: str | None = None
    output: dict[str, Any] = Field(default_factory=dict)
    trace: list[dict[str, Any]] = Field(default_factory=list)
    budget: dict[str, Any] = Field(default_factory=dict)
    prompt_version: str
    policy_sha256: str | None = None
    host: dict[str, str] = Field(default_factory=dict)


def validate_result(inv: HostedInvocation, res: HostedResult) -> list[str]:
    """Problems that make a hosted result unusable; an empty list means the shape and limits are respected."""
    from factory.governance import charter_for

    problems: list[str] = []
    for name in ("role", "run_id", "bank_id", "prompt_version", "policy_sha256", "harness_sha256"):
        if getattr(inv, name) != getattr(res, name):
            problems.append(f"{name} mismatch")
    if res.status != "ok":
        problems.append(f"refused:{res.reason or 'unspecified'}")
        return problems
    b = res.budget
    if any(isinstance(b.get(k), bool) or not isinstance(b.get(k), int) or b[k] < 0 for k in ("llm_calls", "plans", "tokens")):
        return [*problems, "budget missing or invalid"]
    llm_calls, plans, tokens = b["llm_calls"], b["plans"], b["tokens"]
    if llm_calls > inv.budget.max_llm_calls or plans > inv.budget.max_plans:
        problems.append("budget limit exceeded")
    if tokens > inv.budget.max_tokens and b.get("exhausted") != "tokens":
        problems.append("token limit exceeded without stopping")
    if len(res.trace) > MAX_TRACE_EVENTS:
        problems.append("trace too long")
    allowed = charter_for(inv.role, set(inv.allowed_tools)).tools & set(inv.allowed_tools)
    used = {str(e.get("tool")) for e in res.trace if e.get("kind") == "tool_call"}
    if used - allowed:
        problems.append(f"tools outside the charter: {sorted(used - allowed)}")
    if set(res.output) != OUTPUT_KEYS[inv.role]:
        problems.append("unexpected output shape")
    elif inv.role == "a1-understanding" and not isinstance(res.output["claims"], list):
        problems.append("claims must be a list")
    elif inv.role == "a2-conversion-testing" and not all(isinstance(res.output[k], list) for k in ("plans", "escalations", "probe_results")):
        problems.append("plans, escalations and probe_results must be lists")
    elif inv.role == "a5-evidence" and not isinstance(res.output["draft"], dict):
        problems.append("draft must be an object")
    return problems
