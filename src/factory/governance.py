"""Agent charter and registry: the case's five agents, their autonomy level, the only tools each may hold, where they
may run, which identity they act as, which data boundary they stay inside and the humans accountable for them
(A7, A3; masterclass "Agentic Governance in AI": identity, owner/sponsor, registry, lineage).

The charter is enforced in code: ``build_agent`` refuses an agent name without a charter entry and any tool that the
charter does not list, and the orchestrator refuses a host the entry does not allow. Pass/fail, alerts, approvals,
permits and acceptance are never agent capabilities; they belong to the deterministic oracle/rules or to a named human
role (``human_gate``). Accountability for an agent's behaviour stays with a human ``owner`` role and the executive
``sponsor``; it is never assigned to the agent itself. ``registry_manifest`` exports the same table as JSON for an
external inventory (for example registering custom agents in Foundry Control Plane); the code remains the source of
truth. Tests check this table against the case. Lookups use the domain-neutral ``verigate`` charter registry (ADR-I11).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Literal

from verigate.governance import CharterRegistry
from verigate.governance import CharterViolation as CharterViolation

if TYPE_CHECKING:
    from factory.harness.config import HarnessBundle

Autonomy = Literal["L1", "L2", "L3", "L4"]
Host = Literal["inprocess", "foundry-hosted"]
RiskTier = Literal["low", "medium", "high"]

# The scenario brief names the consortium CIO council as executive sponsor.
SPONSOR = "Consortium CIO council"
FACTORY_OWNER = "Federation.PMO (migration factory lead)"
REGISTRY_SCHEMA = "factory.agent-registry/v1"

WORKER_IDENTITY = "bank worker managed identity (in-process); dedicated Entra agent identity per hosted agent (foundry-hosted)"


@dataclass(frozen=True)
class AgentCharter:
    agent_id: str
    case_agent: str
    autonomy: Autonomy
    runtime_name: str
    tools: frozenset[str]
    may_decide: str
    decided_deterministically: str
    human_gate: str
    owner: str
    sponsor: str = SPONSOR
    hosts: frozenset[str] = field(default_factory=lambda: frozenset({"inprocess"}))
    identity: str = WORKER_IDENTITY
    data_boundary: str = "bank"
    data_access: str = ""
    risk_tier: RiskTier = "medium"
    lifecycle: str = "active"


CHARTER: tuple[AgentCharter, ...] = (
    AgentCharter(
        "A1",
        "Gateway understanding agent",
        "L4",
        "a1-understanding",
        frozenset({"list_assets", "read_asset", "search_assets", "get_static_graph", "submit_catalog"}),
        "which cited evidence to read next and how to phrase draft claims",
        "citation checks; uncited or contradictory claims stay Unverified; instruction-like asset text is flagged as data",
        "Legacy expert promotes a claim to specification",
        FACTORY_OWNER,
        hosts=frozenset({"inprocess", "foundry-hosted"}),
        data_access="synthetic legacy assets of this bank, read-only (untrusted text treated as data)",
        risk_tier="medium",
    ),
    AgentCharter(
        "A2",
        "Conversion test agent",
        "L4",
        "a2-conversion-testing",
        frozenset({"get_failure_summary", "get_known_risks", "get_bank_context", "get_probe_catalog", "run_probes", "request_oracle_change", "finish"}),
        "which typed catalogue probes to run next inside the plan budget",
        "oracle verdicts, mandatory suite, plan/LLM/token budget; over-limit plans are refused whole",
        "Test lead reviews oracle-change requests; results are published, never self-approved",
        FACTORY_OWNER,
        hosts=frozenset({"inprocess", "foundry-hosted"}),
        data_access="signed kit catalogue, bank profile, mandatory verdicts; probes judged by the independent oracle API",
        risk_tier="medium",
    ),
    AgentCharter(
        "A3",
        "Resilience drill agent",
        "L3",
        "a3-resilience-drill",
        frozenset({"get_permit", "run_drill", "finish"}),
        "which optional drills to combine inside the SimPermit",
        "permit scope (sim-* of this bank, faults, limits, expiry, revocation) re-checked before every injection; drill pass/fail",
        "Bank.<bank>.ResilienceLead issues the SimPermit (not the run requester) and signs off cleanup",
        "Bank.<bank>.ResilienceLead",
        # The agent stays with the worker that re-checks the permit; drills execute in the simulation boundary
        # (local twin, or one network-isolated ACA sandbox per drill with DRILL_HOST=aca-sandbox).
        identity="bank worker managed identity; drill sandboxes hold no identity or credentials",
        data_access="the SimPermit and the simulation twin only",
        risk_tier="high",
    ),
    AgentCharter(
        "A4",
        "Cutover monitoring agent",
        "L2",
        "a4-cutover-explainer",
        frozenset(),
        "the wording of an explanation for an alert that already exists",
        "alerts from the CAB-frozen rollback criteria; available options after the irreversible point",
        "Federation.CAB records Hold / rollback / forward-fix; execution happens outside the product",
        FACTORY_OWNER,
        identity="federation monitor managed identity",
        data_boundary="federation (authorised anonymised metrics and receipts only)",
        data_access="alert facts already decided by the deterministic monitor",
        risk_tier="medium",
    ),
    AgentCharter(
        "A5",
        "Evidence compilation agent",
        "L4",
        "a5-evidence",
        frozenset(),
        "the order and wording of draft narrative claims",
        "required artifacts, digests, signatures; unsupported claims stay Unverified and gaps stay Incomplete",
        "Bank.<bank>.Auditor (not the requester) accepts or rejects the package",
        FACTORY_OWNER,
        hosts=frozenset({"inprocess", "foundry-hosted"}),
        data_access="committed step summaries and artifact ids of this run (never signing keys)",
        risk_tier="medium",
    ),
)

BY_RUNTIME_NAME = {c.runtime_name: c for c in CHARTER}

# Approved and candidate deployments: version, published retirement date (checked 2026-12-31; confirm before planning),
# where Azure processes a request, and whether the model reasons. In Japan East, gpt-4.1-mini and gpt-4o are the only
# chat models offered as Regional Standard; the newer ones are processed inside the APAC data zone (ADR-E04/I03).
_SCHEDULE = "https://learn.microsoft.com/azure/foundry/openai/concepts/model-retirement-schedule"
_MODELS_API = "Azure Cognitive Services model list, japaneast (deprecation.inference)"
MODEL_LIFECYCLE: dict[str, dict[str, Any]] = {
    "gpt-4.1-mini": {"version": "2025-04-14", "retires": "2027-04-14", "sku": "Standard", "reasoning": False, "source": _SCHEDULE},
    "gpt-4o": {"version": "2024-11-20", "retires": "2027-04-14", "sku": "Standard", "reasoning": False, "source": _SCHEDULE},
    "gpt-5.4-mini": {"version": "2026-03-17", "retires": "2027-09-21", "sku": "DataZoneStandard", "reasoning": True, "source": _SCHEDULE},
    "gpt-6-luna": {"version": "2026-09-22", "retires": "2028-03-11", "sku": "DataZoneStandard", "reasoning": True, "source": _SCHEDULE},
    "gpt-6.2-sol": {"version": "2026-11-17", "retires": "2027-11-17", "sku": "DataZoneStandard", "reasoning": True, "source": _MODELS_API},
    "gpt-6.3-astra": {"version": "2026-12-11", "retires": "2027-12-11", "sku": "DataZoneStandard", "reasoning": True, "source": _MODELS_API},
}


def is_reasoning_model(deployment: str) -> bool:
    """Models that are not listed get no reasoning parameters: the service default applies."""
    return bool(MODEL_LIFECYCLE.get(deployment, {}).get("reasoning"))


RETIREMENT_WARNING_DAYS = 180


def model_lifecycle(deployments: list[str], today: date) -> list[dict[str, Any]]:
    """Retirement status per approved deployment; "Unknown" when no date is recorded (never assumed safe)."""
    out = []
    for name in deployments:
        entry = MODEL_LIFECYCLE.get(name)
        if entry is None:
            out.append({"deployment": name, "status": "Unknown"})
            continue
        days = (date.fromisoformat(entry["retires"]) - today).days
        status = "Retired" if days <= 0 else "RetiringSoon" if days <= RETIREMENT_WARNING_DAYS else "Supported"
        out.append({"deployment": name, **entry, "days_left": days, "status": status})
    return out


_REGISTRY = CharterRegistry(CHARTER)


def charter_for(runtime_name: str, tool_names: set[str]) -> AgentCharter:
    """Returns the charter entry or raises before an agent with undeclared capabilities can be built."""
    return _REGISTRY.charter_for(runtime_name, tool_names)


def require_host(runtime_name: str, host: str) -> AgentCharter:
    """Refuses to run an agent on a host its registry entry does not allow (for example A3 or A4 as hosted agents)."""
    return _REGISTRY.require_host(runtime_name, host)


def charter_table() -> list[dict[str, object]]:
    return [
        {
            "agent_id": c.agent_id,
            "case_agent": c.case_agent,
            "runtime_name": c.runtime_name,
            "autonomy": c.autonomy,
            "tools": sorted(c.tools),
            "may_decide": c.may_decide,
            "decided_deterministically": c.decided_deterministically,
            "human_gate": c.human_gate,
            "owner": c.owner,
            "sponsor": c.sponsor,
            "hosts": sorted(c.hosts),
            "identity": c.identity,
            "data_boundary": c.data_boundary,
            "data_access": c.data_access,
            "risk_tier": c.risk_tier,
            "lifecycle": c.lifecycle,
        }
        for c in CHARTER
    ]


def registry_manifest(
    *,
    bank_id: str | None,
    agent_host: str,
    model: str,
    prompt_version: str,
    policy: dict[str, Any],
    deployments: list[str] | None = None,
    today: date | None = None,
    harness: HarnessBundle | None = None,
) -> dict[str, Any]:
    """Machine-readable registry for an external inventory. Content-free: no prompts, keys or bank data."""
    agents = []
    for row in charter_table():
        active_host = agent_host if agent_host in row["hosts"] else "inprocess"  # type: ignore[operator]
        definition = harness.agent(str(row["runtime_name"])) if harness is not None else None
        agents.append(
            {
                **row,
                "active_host": active_host,
                "model_deployment": definition.model if definition is not None else model,
                "prompt_version": prompt_version,
                **({"configured_tools": list(definition.tools), "harness": harness.ref()} if definition is not None and harness is not None else {}),
            }
        )
    return {
        "schema": REGISTRY_SCHEMA,
        "scope": bank_id or "federation",
        "sponsor": SPONSOR,
        "runtime_policy": policy,
        "models": model_lifecycle(deployments or [model], today or date.today()),
        "agents": agents,
        "authority": "code (src/factory/governance.py); this export is a copy for inventories and never grants capabilities",
    }
