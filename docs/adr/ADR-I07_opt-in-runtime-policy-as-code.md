# ADR-I07 Enforce an opt-in runtime policy as code inside the agent charter

English | [日本語](./ADR-I07_opt-in-runtime-policy-as-code.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted; implemented locally as opt-in (off by default); not deployed to Azure |
| First issued/revised | 2026-11-06 / 2026-11-24 |
| Related | PRD 14.1.6, 14.4, NFR-14; [ADR-A03](./ADR-A03_deterministic-guardrails-with-optional-apim.md), [ADR-I02](./ADR-I02_sql-persisted-state-graph-and-role-agents.md) |

This record is for people who govern the AI agents or change their rules. The charter is the table in code that fixes each agent's tools, owner and level of autonomy. An optional policy, stored as a versioned JSON file, can restrict an agent further. It can never permit anything that the charter does not. The policy is off by default and has been tested only locally.

## Context and options

Agents read untrusted assets, call tools and write text that people rely on. Controlling them requires named owners and a record of what each agent did. It also requires graded responses: deny, escalate, mask or warn. These responses are needed at the prompt, tool and response boundaries, ideally before a call that costs money. No versioned, declarative policy existed to provide them.

| Option | Decision |
| --- | --- |
| Prompt wording only | Rejected: it can be neither enforced nor audited |
| External agent-governance SDK or policy service | Not now: no option that processes data in the country has been evaluated; reassess |
| Open Policy Agent (OPA) sidecar (Rego) | Not now: it adds a process and a language per bank for a small, typed rule set; reconsider if the alliance standardizes on OPA |
| Gateway policies only (APIM) | Complementary: a gateway sees model traffic but not tool calls (ADR-A03) |
| **In-process policy as code (selected)** | The same JSON policy and named detectors attach to the SDK's model and tool guards ([I10](./ADR-I10_shared-copilot-sdk-harness.md)); no new network hop |

## Decision

This record adds a policy layer on top of the [shared invariants](./README.md#shared-invariants).

**The policy is optional and can only tighten.** `src/factory/policy.py` evaluates four hooks: `pre_model`, `post_model`, `pre_tool` and `post_tool`. It does so only when `FACTORY_RUNTIME_POLICY` names a policy (on Azure, `default`). When the policy is off, nothing changes.

The policy runs after the charter and the allowlist. It has no “allow” rule. A call that matches no rule stays allowed within the charter.

**Conditions are data.** A rule refers to a named detector or to a numeric threshold for an argument. The detectors are fixed in code: `iso_message`, `card_pan` (with a Luhn check), `account_like`, `instruction_like` and `production_target`.

If the policy is enabled but missing or invalid, the preflight check blocks the run (`BlockedConfiguration`) and `build_agent` refuses to build an agent.

**Five outcomes.** When several rules match, the strictest outcome applies: **deny > escalate > transform > warn > allow**.

| Outcome | What happens |
| --- | --- |
| Deny | At a model hook, the agent stops (`PolicyDenied`); at `pre_model` this happens before any budget is charged. At `pre_tool`, the tool is skipped. At `post_tool`, its result is withheld |
| Escalate (`pre_tool`) | The tool is skipped, and the decision goes to a named human role |
| Transform | The matching text is masked before the model or the trace sees it |
| Warn | The call proceeds and is flagged |
| Allow | The call proceeds |

**Records contain no content.** Every decision other than allow goes to the bank's private trace, a span event and a log. The entry gives the rule, hook, outcome and detector, and never the matched text.

Each step summary carries the policy ID, version, SHA-256, counts and escalations. `/api/governance` reports whether the policy is off, enforced or invalid.

**Default rules.** The bundled policy is [`runtime-default.json`](../../src/factory/policies/runtime-default.json):

| Rule | Hook | Effect |
| --- | --- | --- |
| RP-01, RP-02 | `pre_model` | Deny raw ISO messages and card numbers |
| RP-03, RP-04 | `pre_tool` | Deny production-like targets and card numbers |
| RP-05 | `pre_tool` | Escalate optional drills by A3 (the drill agent) above 1.5x load to `Bank.<bank>.ResilienceLead`, even if the SimPermit (the drill permit) allows them |
| RP-06, RP-07 | `post_tool` | Mask card numbers and account-like numbers |
| RP-08 | `post_tool` | Warn about instruction-like text in the assets that A1 (the understanding agent) reads |
| RP-09 | `post_model` | Mask card numbers |
| RP-10 | `post_model` | Warn about instruction-like text |

**Lineage is always recorded.** Lineage does not depend on the policy being on. Agent and tool spans appear under `factory.run` and `factory.step` and contain no content. They carry IDs, autonomy, owner, sponsor, digests and the policy version. For a tool result they carry its digest and size. The SDK's own telemetry is off ([agent harness](../agent-harness.md#4-python-containers-and-hosted-execution)).

Private traces keep typed arguments. Text longer than 160 characters and all tool results are replaced with a digest and size.

After three tool requests outside the charter, the agent stops (`ToolDenied`).

This lineage replaces Agent Framework's instrumentation. It does not replace the requirements of NFR-14.

**Pinning and accountability.** A run stores a snapshot of the validated policy, and resuming never reloads it. A worker and its hosted agents must agree on the policy's digest.

The charter names a human owner role for each agent and an executive sponsor, the alliance's CIO council from the scenario. No agent is accountable.

## Consequences and validation

[test_policy](../../tests/test_policy.py) and [test_governance](../../tests/test_governance.py) cover these points:

- The policy is off by default, and a faulty configuration fails closed.
- The limits of the charter hold.
- All five outcomes work. An escalated drill does not run, and a `pre_model` deny costs no budget.
- Masking happens before the trace is written, and the spans contain no content.
- Oracle results do not change.

The existing test suites also pass with the policy on.

**A known false positive.** On the synthetic build `gw-x-corr`, RP-07 (`account_like`, 7 or more digits) masks `status[98301399]` in the result of A2's `get_failure_summary`. A test shows that probes and verdicts are unaffected. Detectors based on regular expressions are not data loss prevention (DLP), and they miss cases (ADR-A03).

**Burdens.** The rules must be reviewed for every new tool or agent. Policy changes are reviewed in the same way as rule versions (ADR-C01).

**A limit of in-process checks.** A compromised worker image could bypass them. Image provenance (ADR-C03) and the absence of production credentials (HG-AUTH) remain the primary controls.

**Unproven.** Deployment on Azure, latency under load, and review by the change board (CAB) or auditors.

## Reassessment and sources

- **A governance SDK or Purview SDK middleware that processes data in the country becomes available.** Compare it using these tests. Migrate if it keeps the same behavior: fail closed, tighten only, and record no content.
- **OPA becomes the standard.** Translate the rules and keep the detectors as inputs.
- **The model gateway is enabled (`AI_GATEWAY`).** Keep this policy for tool calls.

Sources:

- [Agent Framework observability](https://learn.microsoft.com/en-us/agent-framework/user-guide/agents/agent-observability) (instrumentation and the setting for sensitive data; verified locally on 1.24.0)
- [APIM inbound private endpoint](https://learn.microsoft.com/en-us/azure/api-management/private-endpoint)
