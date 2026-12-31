# ADR-I08 Run A1, A2 and A5 as in-bank Foundry hosted agents (opt-in), with the worker as verifier

English | [日本語](./ADR-I08_in-bank-foundry-hosted-agents.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted; implemented locally as opt-in (`AGENT_HOST=foundry-hosted`, off by default); not deployed to Azure |
| First issued/revised | 2026-11-07 / 2026-11-24 |
| Related | PRD 14.1.2, 14.1.6, 14.4; [ADR-A01](./ADR-A01_reject-centralized-hosted-agents.md) (partly superseded), [ADR-I02](./ADR-I02_sql-persisted-state-graph-and-role-agents.md), [ADR-I04](./ADR-I04_isolate-oracle-image-identity-auth.md), [ADR-I07](./ADR-I07_opt-in-runtime-policy-as-code.md) |

This record is for engineers who decide where the AI agents run. As an option, three agents can run in the bank's own Microsoft Foundry project, each with its own identity: A1 (understanding), A2 (conversion testing) and A5 (evidence drafting). They return only drafts. The bank's worker checks every draft and keeps the state, the keys and the verdicts. The option is off by default and has not been deployed to Azure.

## Context and options

In the MVP, agents A1, A2, A3 and A5 share the identity of the worker. That identity also holds the signing key, the role that writes Blobs and access to the state database.

The "Agentic Governance in AI" masterclass (2026-11-03) asked for more: an identity, owner and sponsor for each agent, a registry, lineage and least privilege.

Foundry hosted agents were checked on 2026-11-07. They are generally available in Japan East and Japan West. Each agent gets its own Entra identity and endpoint, sessions isolated in virtual machines, outbound traffic injected into the VNet, and OpenTelemetry. The integration with Agent Framework for Python is a prerelease.

| Option | Decision |
| --- | --- |
| All agents in the worker (status quo) | Default placement. Simplest, but agents have no identity of their own (the old measurements predate the SDK migration) |
| All five in one alliance project | Rejected again (ADR-A01): bank details would leave the bank (HG-LOCAL/SHARE) |
| Host every role, including A3 and A4 | Rejected: A3 (drills) stays with the code that rechecks the SimPermit, the drill permit. A4 (monitoring) runs in the alliance's monitor on facts that may be shared |
| **A1, A2 and A5 in one Foundry project per bank; the worker orchestrates and verifies (selected, opt-in)** | Agents get their own identity and sandbox, while state, keys, approvals and verdicts stay where they are |
| Foundry prompt agents | Not chosen: the charter, budgets, tools and policy are code shared by both hosts (I10) |

## Decision

This record adds placement, identities and draft verification to the [shared invariants](./README.md#shared-invariants).

**Placement.** With `AGENT_HOST=foundry-hosted`, the worker calls its bank's hosted agent with its own identity. That identity has `Azure AI User` on this project only. Baseline runs call no hosted agent.

**The worker verifies every draft.** The host runs the same guards and returns a draft. The worker then checks it:

- **A1.** Citations are checked again against the worker's own index. Statuses sent by the host are ignored.
- **A2.** Every plan is replayed and judged by the bank's oracle under the worker's identity. Mismatches are counted and raise an alert, and the worker's verdicts are kept.
- **A5.** References and numbers are checked against the facts of the run.
- **Signing.** Only the worker signs.

**The worker fails closed.** The host echoes the run, bank, role, prompt, digests, tools and usage. All of them must match and stay within the budget. If the worker rejects the reply or cannot reach the host, the result is `HostedAgentFailed`. The budget reserved for the call is kept, because a lost reply cannot prove that nothing was used. The deterministic checks continue.

**The host refuses unregistered calls.** It does so before any model client exists. It refuses:

- another bank or role, and A3 or A4;
- a prompt, digest, model or tool selection that does not match;
- for A2, kit content that differs.

**Identity.** Each agent has its own Entra identity. All three have `Cognitive Services OpenAI User` on the account in the country. Only A2 may call its bank's oracle. None of them can approve anything or hold signing keys, storage access or SQL access.

**Registry and lineage.** `governance.py` records each agent's owner, sponsor, hosts, identity, data boundary and access, risk tier and lifecycle. `factory governance export` writes a copy that contains no content; the code stays authoritative. `traceparent` links the hosted traces to the bank's private trace.

**Infrastructure (opt-in).**

- Each bank has one Foundry project and the roles above. Outbound agent traffic uses a dedicated subnet under the NSG that denies Internet access.
- A `hosted` image target serves port 8088, `/readiness` and `/invocations`. It does not contain the golden catalogue.
- The azd template is `infra/hosted-agents/azure.yaml` ([deployment guide](../../infra/DEPLOY.md#53-opt-in-follow-up-steps)).
- The official invocations adapter is optional and not in the lockfile, because it would downgrade the shared `wrapt` package.

## Consequences and validation

[ADR-I10](./ADR-I10_shared-copilot-sdk-harness.md) uses the same SDK runner in both hosts. Update both images together.

[test_hosted](../../tests/test_hosted.py) and [test_governance](../../tests/test_governance.py) run the hosted path over HTTP against an ASGI emulator. They cover these points:

- The expected roles are called.
- Statuses are checked again, and inverted verdicts are overruled.
- A result that goes outside the charter is rejected.
- When the host is down, the call fails closed and the mandatory suite still runs.
- Calls are refused before any model client exists.

**Benefits.** Each agent has its own identity and least privilege. Sessions are isolated in virtual machines. The platform provides scaling and observability.

**Burdens.** Every call adds a network hop, which is recorded. The work of A2 is done twice. There are two deployment paths, Terraform and `azd ai agent`. Some SDK parts are prereleases.

**Unproven on Azure.**

- Deployment, invocation, latency and cost.
- Which Invocations version the azd extension accepts.
- Whether agents in the injected subnet can resolve the internal oracle through Container Apps DNS.
- Where the session state (`$HOME`, state store) is kept. For HG-RES, the domestic-processing gate, this is Unknown until it has been checked.

## Reassessment and sources

- **Making it the default.** An Azure run must first show that discovery is at least as good as in-process and that replay produces zero mismatches. Latency, cost and the location of session state for HG-RES must also be known.
- **Withdrawing it.** Withdraw the option if network injection is unavailable in the bank's region or if session data leaves the country.
- **Agent inventory.** Look again at Foundry Control Plane and Agent 365 when the alliance needs the inventory.

Sources (checked 2026-11-07):

- [What are hosted agents?](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents) (GA, isolation, identity, regions, private networking)
- [Hosted agent runtime contract](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agent-contract)
- [Foundry hosted agents with Agent Framework](https://learn.microsoft.com/agent-framework/hosting/foundry-hosted-agent)
- [azure.yaml reference for hosted agents](https://learn.microsoft.com/azure/foundry/agents/concepts/azure-yaml-reference)
- [Microsoft Entra Agent ID](https://learn.microsoft.com/entra/agent-id/what-is-microsoft-entra-agent-id)
- [Foundry Control Plane](https://learn.microsoft.com/azure/foundry/control-plane/overview)
