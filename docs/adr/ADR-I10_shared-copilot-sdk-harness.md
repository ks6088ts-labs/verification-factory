# ADR-I10 Share a configuration-driven Copilot SDK harness across execution environments

English | [日本語](./ADR-I10_shared-copilot-sdk-harness.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted; workers ran on Azure on 2026-12-12 with default settings; IDE entry and hosted mode local only |
| First issued/revised | 2026-11-24 |
| Related | PRD 14.1.2, 14.1.6; US-09, US-19, US-21; NFR-12, NFR-14; ADR-I02, I07, I08 |

This record is for engineers who configure the AI agents or upgrade their runtime. All agents run on the GitHub Copilot SDK, inside one shared harness that enforces permissions and budgets. Reviewed configuration files, not Python code, define each company's prompts, tools, models and limits. An IDE or command line can start a formal run, but a chat there is only a draft.

## Context and options

Prompts, tools, models and budgets were tied to Python code and Agent Framework. Adjusting them for a company meant changing code. Copying the same text into an IDE would not have carried over the enforcement.

| Option | Decision |
| --- | --- |
| Markdown strings with separate IDE and app loops | Rejected: sharing text does not share permissions, budgets or verification |
| Agent Framework behind MCP | Feasible, not selected: the direction is a single foundation on the Copilot SDK |
| A native IDE agent certifies formal runs | Rejected: not all restrictions carry over, and a chat is not a verdict |
| **Copilot SDK + reviewed configuration bundle + shared guarded runner** | Selected: the IDE and CLI call the same formal-run service; IDE chat stays a draft |
| SDK v2's default native in-process runtime | Not selected: a native crash can stop the app, and each client must keep its own HOME, environment and working directory |

## Decision

The [shared invariants](./README.md#shared-invariants) apply. This includes the policy outcomes and the rule that the policy is off by default. The [agent harness guide](../agent-harness.md) covers setup, pinned versions and migration.

**Configuration.** `.github/agents`, `.github/skills` and `.github/harness` hold the role instructions, Skills and company profiles. A strict resolver applies one default and one company profile. It uses no personal customizations and runs no code from the configuration.

**Runtime.** `microsoft-copilot-sdk` 2.0.1 and runtime 1.0.114 are pinned, and the runtime is verified by checksum. It runs in empty mode as a managed child process that communicates over stdio. It never falls back to another transport. CAPI is disabled, so only the host's guarded connection serves model calls for a bank.

**Budget authority.** `CopilotRequestHandler` admits each request, stores a durable reservation, limits the inference and checks usage and output. SDK callbacks alone are not the authority for budgets.

**Fixed configuration per run.** The bundle and its digest are frozen when a run is created. A resumed run uses the saved bundle.

**IDE entry.** `factory-run` in the IDE uses MCP tools that are bound to a scope. The API compares the expected bundle digest before it creates a run. The bridge cannot issue permits, sign, approve or accept evidence.

**Hosted agents.** Hosted A1, A2 and A5 (understanding, conversion testing and evidence drafting) stay opt-in. They use a v2 contract that checks the bundle and capabilities. If the usage on the host is unknown, its reservation is kept.

**Packaging.** Wheels and the app and hosted images ship the same configuration. They never contain the oracle's golden data. Endpoints, identities and country gates belong to the deployment; a Skill has no authority over them.

**What this replaces.** This decision supersedes the choice of Agent Framework in I02 and the way I07 attached its middleware. The SQL, safety and policy semantics of those records stay, and so does the boundary in I08. A new SDK does not approve inference in another country. A Copilot session used for development does not become bank evidence.

## Consequences and validation

**Tests.**

- For two synthetic companies, changing only the profile changes the prompt, Skills, model, tools and limits.
- Offline tests use a scripted model provider. They cover the SDK, persistence, hosted execution, MCP and a wheel installed outside the checkout.
- Together these tests check guards, usage, cancellation, snapshots, idempotency and repeated verification.
- The Makefile gates also apply.

**Breaking changes.** Agent Framework and the environment variables for tuning are gone. The hosted contract is v2, and so is the SDK. A run whose snapshot is incompatible or missing cannot be resumed. Update the images and the pinned versions together. There is no v1 compatibility layer. Existing data and signed evidence are not changed.

**Burdens.** A runtime of the matching version must be distributed. One response can exceed the token budget. When usage is uncertain, the recorded amount is a conservative reservation and not a billing figure.

**Measured on Azure.** Inference and quality on this runtime were measured on 2026-12-12. A2's discovery rate fell, and A1's recall with gpt-4.1-mini dropped to 0.067 (ADR-I03). The November evidence does not cover this runtime.

**Unproven.** The cause of that drop, overhead under load, other operating systems and customer acceptance.

## Reassessment and sources

Rerun the enforcement and isolation tests when any of these happens:

- the SDK or runtime is upgraded;
- a callback or the wire API changes;
- a role or tool is added;
- a native IDE agent is given more authority.

If a hard gate fails, never replace it with an asynchronous, best-effort stop.

Sources:

- [SDK 2.0.1 release](https://github.com/microsoft/copilot-sdk/releases/tag/v2.0.1), [Python distribution](https://pypi.org/project/microsoft-copilot-sdk/2.0.1/), [SDK v2 migration guide](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/v2-breaking-changes.md), [in-process hosting limitations](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/setup/in-process-runtime.md)
- [SDK custom agents](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/custom-agents), [Skills](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/skills), [discovery](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/customization-locations), [Empty mode/isolation](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/multi-tenancy), [usage](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/usage-and-billing), [credits limits](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/session-limits), [BYOK](https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/byok), [runtime preparation](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/bundled-cli)
- [VS Code compatibility limitations](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference)
- The SDK's public request-handler API was inspected and exercised locally.
