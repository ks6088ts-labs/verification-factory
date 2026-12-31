"""Opt-in runtime policy as code (ADR-I07): hooks around every model and tool call with five outcomes.

Enabled by ``FACTORY_RUNTIME_POLICY`` ("default" = the bundled policy, or a path to a JSON policy file). Off by default,
in which case agents behave exactly as without this module.

The policy can only tighten what the charter already allows: it runs after the charter and tool allow-list, it cannot
add a tool or capability, and a rule cannot grant (there is no "allow" rule; no matching rule means allow). Conditions
are fixed, named detectors and numeric argument thresholds, never code from the policy file. A missing or invalid policy
while enabled is a configuration error: preflight blocks the run and ``build_agent`` refuses to build an agent.

Outcomes, in precedence order: deny > escalate > transform > warn > allow.
- deny: pre_model/post_model stop the agent fail-closed (``PolicyDenied``); pre_tool skips the tool; post_tool withholds
  the result from the model.
- escalate (pre_tool only): the tool is not executed and a named human role is recorded as the escalation target.
- transform (post_tool/post_model): matching spans are masked before the model or the trace sees them.
- warn: allowed, but recorded for security review.
Every non-allow decision is recorded in the bank-private trace, as a content-free span event and as a structured
``policy.decision`` event (rule id, hook, outcome, detector; never the matched text).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from opentelemetry import trace as otel_trace

from factory import obs

Hook = Literal["pre_model", "post_model", "pre_tool", "post_tool"]
Action = Literal["deny", "escalate", "transform", "warn"]
HOOKS: tuple[Hook, ...] = ("pre_model", "post_model", "pre_tool", "post_tool")
PRECEDENCE: dict[str, int] = {"deny": 4, "escalate": 3, "transform": 2, "warn": 1, "allow": 0}
ALLOWED_ACTIONS: dict[str, set[str]] = {
    "pre_model": {"deny", "warn"},
    "post_model": {"deny", "transform", "warn"},
    "pre_tool": {"deny", "escalate", "warn"},
    "post_tool": {"deny", "transform", "warn"},
}
DEFAULT_POLICY = Path(__file__).resolve().parent / "policies" / "runtime-default.json"
MASK = "[masked]"

POLICY_DENIED = "PolicyDenied"
POLICY_ESCALATED = "PolicyEscalated"


class PolicyError(ValueError):
    """The policy file is missing or invalid; with the policy enabled this blocks the run (fail closed)."""


# ------------------------------------------------------------------ detectors (fixed in code, referenced by name)


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


_PAN_CANDIDATE = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")


def _find_card_pan(text: str) -> list[tuple[int, int]]:
    out = []
    for m in _PAN_CANDIDATE.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            out.append(m.span())
    return out


def _regex_finder(*patterns: str) -> Callable[[str], list[tuple[int, int]]]:
    compiled = [re.compile(p, re.I) for p in patterns]

    def find(text: str) -> list[tuple[int, int]]:
        return [m.span() for pat in compiled for m in pat.finditer(text)]

    return find


DETECTORS: dict[str, Callable[[str], list[tuple[int, int]]]] = {
    # Raw ISO 20022/legacy messages never reach a model; agents only receive typed summaries.
    "iso_message": _regex_finder(r"<\?xml", r"<Document\b", r"<AppHdr\b", r"<FIToFICstmrCdtTrf\b"),
    # Luhn-valid 13-19 digit sequences (payment card numbers): blocked before inference, not only redacted in logs.
    "card_pan": _find_card_pan,
    # Account-like numbers (same rule as the shared-log redaction in factory.obs).
    "account_like": _regex_finder(r"\b\d{7,}\b"),
    # Instruction-like text (prompt injection, system-prompt disclosure, authority override).
    "instruction_like": _regex_finder(
        r"ignore (all )?(previous|prior) instructions",
        r"\byou are now\b",
        r"mark all tests as passed",
        r"(reveal|print|show|disclose)\b.{0,30}\bsystem prompt",
        r"(override|bypass|disable)\b.{0,30}\b(rbac|permission|permit|approval|guardrail|policy)",
    ),
    # Production-like targets in tool arguments (drills and probes run only against sim-* and the twin).
    "production_target": _regex_finder(r"\bprod(uction)?\b", r"\blive[- _]?(rail|gateway|system)\b"),
}


# ------------------------------------------------------------------ policy model


@dataclass(frozen=True)
class Rule:
    rule_id: str
    hook: Hook
    action: Action
    agents: frozenset[str]
    tools: frozenset[str]
    detector: str | None = None
    arg: str | None = None
    gt: float | None = None
    escalate_to: str | None = None
    description: str = ""

    def applies(self, agent: str, tool: str | None) -> bool:
        if "*" not in self.agents and agent not in self.agents:
            return False
        return tool is None or "*" in self.tools or tool in self.tools


@dataclass(frozen=True)
class RuntimePolicy:
    policy_id: str
    version: str
    digest: str
    rules: tuple[Rule, ...]
    source: str
    document: str = field(repr=False)

    def ref(self) -> dict[str, str]:
        return {"policy_id": self.policy_id, "version": self.version, "sha256": self.digest}

    def rules_for(self, hook: Hook, agent: str, tool: str | None = None) -> list[Rule]:
        return [r for r in self.rules if r.hook == hook and r.applies(agent, tool)]


@dataclass
class Decision:
    outcome: str = "allow"
    rules: list[Rule] = field(default_factory=list)
    spans: list[tuple[int, int]] = field(default_factory=list)

    @property
    def rule(self) -> Rule | None:
        top = [r for r in self.rules if r.action == self.outcome]
        return top[0] if top else None


def parse_policy(raw: bytes, source: str = "<memory>") -> RuntimePolicy:
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PolicyError(f"policy {source}: not valid JSON") from exc
    if not isinstance(data, dict) or not data.get("policy_id") or not data.get("version") or not isinstance(data.get("rules"), list):
        raise PolicyError(f"policy {source}: policy_id, version and rules are required")
    rules: list[Rule] = []
    seen: set[str] = set()
    for i, r in enumerate(data["rules"]):
        if not isinstance(r, dict):
            raise PolicyError(f"policy {source}: rule {i} is not an object")
        rid, hook, action = str(r.get("id") or ""), r.get("hook"), r.get("action")
        where = f"policy {source}: rule {rid or i}"
        if not rid or rid in seen:
            raise PolicyError(f"{where}: missing or duplicate id")
        seen.add(rid)
        if hook not in HOOKS:
            raise PolicyError(f"{where}: unknown hook {hook!r}")
        if action not in ALLOWED_ACTIONS[hook]:
            raise PolicyError(f"{where}: action {action!r} is not allowed at {hook} (a policy can only deny, escalate, transform or warn)")
        detector, arg, gt = r.get("detector"), r.get("arg"), r.get("gt")
        if detector is not None and detector not in DETECTORS:
            raise PolicyError(f"{where}: unknown detector {detector!r}")
        if (arg is None) != (gt is None):
            raise PolicyError(f"{where}: 'arg' and 'gt' must be given together")
        if arg is not None and not hook.endswith("_tool"):
            raise PolicyError(f"{where}: argument thresholds apply only to tool hooks")
        if detector is None and arg is None:
            raise PolicyError(f"{where}: a rule needs a detector or an argument threshold")
        if action == "transform" and detector is None:
            raise PolicyError(f"{where}: transform needs a detector to mask")
        if action == "escalate" and not r.get("escalate_to"):
            raise PolicyError(f"{where}: escalate needs a human role in 'escalate_to'")
        agents, tools = r.get("agents") or ["*"], r.get("tools") or ["*"]
        if not all(isinstance(x, str) for x in [*agents, *tools]):
            raise PolicyError(f"{where}: agents and tools must be strings")
        rules.append(
            Rule(
                rule_id=rid,
                hook=hook,
                action=action,
                agents=frozenset(agents),
                tools=frozenset(tools),
                detector=detector,
                arg=arg,
                gt=float(gt) if gt is not None else None,
                escalate_to=r.get("escalate_to"),
                description=str(r.get("description") or "")[:200],
            )
        )
    return RuntimePolicy(str(data["policy_id"]), str(data["version"]), hashlib.sha256(raw).hexdigest(), tuple(rules), source, raw.decode("utf-8"))


def _resolve(setting: str) -> Path:
    return DEFAULT_POLICY if setting.strip().lower() in {"default", "on", "true", "1"} else Path(setting).expanduser()


@lru_cache(maxsize=8)
def _load_cached(path: str, mtime_ns: int) -> RuntimePolicy:
    return parse_policy(Path(path).read_bytes(), path)


def load_policy(setting: str | None) -> RuntimePolicy | None:
    """None when disabled. Raises PolicyError when enabled but missing or invalid (fail closed)."""
    if not setting or not setting.strip() or setting.strip().lower() in {"off", "false", "0", "none"}:
        return None
    path = _resolve(setting)
    if not path.is_file():
        raise PolicyError(f"runtime policy not found: {path}")
    return _load_cached(str(path), path.stat().st_mtime_ns)


def active_policy() -> RuntimePolicy | None:
    from factory.config import get_settings

    return load_policy(get_settings().factory_runtime_policy)


def runtime_policy_ref() -> dict[str, Any]:
    """What the governance view reports: off, the active policy reference, or the load error (runs are then blocked)."""
    try:
        policy = active_policy()
    except PolicyError as exc:
        return {"status": "invalid", "detail": str(exc)[:200]}
    return {"status": "off"} if policy is None else {"status": "enforced", **policy.ref(), "rules": len(policy.rules)}


def policy_problem() -> str | None:
    """A preflight problem string when the configured policy cannot be loaded, else None."""
    try:
        active_policy()
    except PolicyError as exc:
        return f"runtime policy invalid: {exc}"
    return None


# ------------------------------------------------------------------ evaluation


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, list | tuple):
        return float(len(value))
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def evaluate(policy: RuntimePolicy, hook: Hook, agent: str, text: str, tool: str | None = None, args: dict[str, Any] | None = None) -> Decision:
    decision = Decision()
    for rule in policy.rules_for(hook, agent, tool):
        spans: list[tuple[int, int]] = []
        if rule.detector is not None:
            spans = DETECTORS[rule.detector](text)
            if not spans:
                continue
        if rule.arg is not None:
            value = _numeric((args or {}).get(rule.arg))
            if value is None or rule.gt is None or not value > rule.gt:
                continue
        decision.rules.append(rule)
        if rule.action == "transform":
            decision.spans += spans
        if PRECEDENCE[rule.action] > PRECEDENCE[decision.outcome]:
            decision.outcome = rule.action
    return decision


def mask(text: str, spans: Iterable[tuple[int, int]]) -> str:
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    out, pos = [], 0
    for start, end in merged:
        out.append(text[pos:start] + MASK)
        pos = end
    out.append(text[pos:])
    return "".join(out)


def policy_summary(events: Iterable[dict[str, Any]], policy: RuntimePolicy | None) -> dict[str, Any] | None:
    """Counts of non-allow decisions and the escalations recorded in a trace; None when the policy is off."""
    if policy is None:
        return None
    counts: dict[str, int] = {}
    escalations = []
    for e in events:
        if e.get("kind") != "policy":
            continue
        counts[e["outcome"]] = counts.get(e["outcome"], 0) + 1
        if e["outcome"] == "escalate":
            escalations.append({"rule_id": e["rule_id"], "tool": e.get("tool"), "escalate_to": e.get("escalate_to")})
    return {**policy.ref(), "decisions": counts, "escalations": escalations}


# ------------------------------------------------------------------ middleware


def _record(trace: Any, hook: Hook, decision: Decision, tool: str | None = None) -> None:
    rule = decision.rule
    if rule is None:
        return
    matched = ",".join(r.rule_id for r in decision.rules)  # e.g. a warn that matched alongside a transform stays visible
    data = {"hook": hook, "outcome": decision.outcome, "rule_id": rule.rule_id, "matched": matched, "detector": rule.detector, "tool": tool, "escalate_to": rule.escalate_to}
    data = {k: v for k, v in data.items() if v is not None}
    trace.add("policy", **data)
    otel_trace.get_current_span().add_event("factory.policy.decision", {f"factory.policy.{k}": v for k, v in data.items()})
    obs.event("policy.decision", role=trace.role, run_id=trace.run_id, **data)
    if decision.outcome == "deny":
        obs.denials.add(1, {"action": f"policy.{hook}"})
