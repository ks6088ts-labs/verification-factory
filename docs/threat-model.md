# Threat model: agents, oracle, evidence and the simulation boundary

English | [日本語](./threat-model.ja.md)

This document is for security, risk and audit readers. For each known threat it gives the control, the test that checks the control, and the risk that remains. It covers the synthetic two-bank reference implementation and its optional extensions, and it is the authority for their security boundaries.

The main protection is a lack of authority. AI agents never decide pass or fail, never approve a wave and never touch production. Bank details stay inside the bank, and the federation sees only signed summaries ([PRD](./prd.md)).

The most important remaining risks are these:

- By default, agents share the worker's identity ([T9](#t9-over-privileged-identity)) and converter code runs in the worker process ([T7](#t7-untrusted-converter-or-drill-code)).
- The storage location of hosted sessions and sandbox data is **Unknown** ([T16](#t16-data-leaves-the-country)).
- Pattern detectors do not replace a data-loss-prevention product ([T4](#t4-data-leakage)).
- Both approved models retire on 2027-04-14 and no successor is listed for the region ([T17](#t17-model-retirement)).

This is a design threat model as of 2026-12-27. It is not a penetration test, a regulator's assessment or a customer's approval. The controls that are always on ran on Azure, most recently on 2026-12-31, when one account held every role ([results](./validation.md#round-4-2026-12-31-on-azure)). The [documentation index](./README.md#terminology-and-limitations) holds the shared status and limitations.

## How to read this document

Each control has one of three states.

| State | Meaning |
| --- | --- |
| on | Always enforced |
| opt-in | Implemented, off by default and not deployed |
| proposal | Not implemented |

Tests are offline tests in this repository, unless the text names an Azure record.

| Term | Meaning |
| --- | --- |
| Oracle | The independent rule checker that decides pass or fail |
| Golden expectations | The oracle's answer key, hidden from the agents |
| Receipt | A bank's signed summary |
| Snapshot | The frozen subject that the change board (CAB) reviews, including the rollback criteria. Freezing is not approval |
| SimPermit | A drill permit issued by a person |
| Sandbox | The boundary around drill and converter code. The default is in-process. With the opt-in `DRILL_HOST=aca-sandbox` (preview), each drill gets a fresh Container Apps sandbox with no identity and with all egress denied |
| Charter | A list in code of the actions and tools each agent may use. Everything else is refused |
| Hosted agent | An agent that runs in Microsoft Foundry with its own identity. Its drafts are checked again before use |
| HG-* | Hard gates: in-country processing (HG-RES), in-bank execution (HG-LOCAL), authorised metrics only (HG-SHARE), no production authority (HG-AUTH) and operational sovereignty (HG-SOV) |
| Prompt Shields | A filter against injected instructions on the model side |
| DLP | Data-loss prevention. The pattern detectors here are not DLP |

### A valid signature is not enough

A valid signature can carry a failed result. Check the issuer and the freshness first. Then check the counts, the evidence status and the frozen decision target independently.

Two tests cover this: a [signed but incomplete receipt](../tests/test_platform.py), and an [accurate failure that a reviewer accepted](../tests/test_web.py). Neither authorises progress.

The [export gate](../src/factory/federation/export_gate.py) limits what is disclosed. It does not prove that nothing can be inferred from aggregates, and it is not evidence of legal anonymity.

## 1. Assets

| ID | Asset | Location | Why it matters |
| --- | --- | --- | --- |
| AS-1 | A bank's legacy assets, cases, verdicts and drill results (synthetic) | The bank's SQL and Blob storage, worker memory | Confidential to each bank (HG-LOCAL) |
| AS-2 | Golden expectations | Oracle image only | If generators can read them, the evaluation means nothing (ADR-I04) |
| AS-3 | Keys that sign evidence and receipts | The bank's Key Vault, non-exportable | A forged signature makes acceptance worthless |
| AS-4 | Approval state: SimPermits, CAB snapshots and decisions | Bank and federation SQL | A wrong approval moves a wave or drill beyond its scope |
| AS-5 | Rollback criteria and monitoring rules | The kit, frozen in snapshots | A changed criterion silently changes the go/no-go decision |
| AS-6 | Model deployments and budgets | AI Services account in Japan East | Cost, residency (HG-RES) and availability |
| AS-7 | Kit and images | GitHub, ACR | Supply-chain integrity (ADR-C03) |

## 2. Actors and trust boundaries

Each bank has its own copy of the following components.

- **Portal.** People use the portal. It drives the worker, and sends only authorised metrics and signed receipts to the federation. The federation holds the metrics, the snapshots and the CAB decisions.
- **Worker.** This is a deterministic orchestrator. It holds the state and budgets, signs evidence and commits results. It calls the oracle, which has a separate image, a separate identity and Easy Auth, and it calls the model. By default, the model may process synthetic data anywhere in the APAC data zone.
- **Optional components.** The worker can also call a separate ACA sandbox for each drill (no identity, all egress denied) and Foundry-hosted versions of A1, A2 and A5 (each with its own Entra identity). Hosted agents reach the model. Only hosted A2 reaches the bank's oracle.

| Actor | Trust | Can | Cannot |
| --- | --- | --- | --- |
| People with Entra app roles | Authenticated and role-checked, with separated duties | Start runs, issue permits, review evidence, decide on waves | Approve their own requests, or approve alone when a quorum applies |
| Agents A1–A5 | **Output is not trusted** | Choose typed tools within the charter and budget | Decide pass or fail, approvals, alerts or permits; reach production |
| Worker | Trusted code with its own identity | Orchestrate, verify and sign evidence | Approve, because it is not a person |
| Hosted agent runtime (opt-in) | Not trusted, isolated by the platform | Draft A1, A2 and A5 results | Sign, write to state or storage, call another bank's oracle |
| Converter and drill code | Untrusted code | Compute observations | Run beside keys or state (when sandboxed) |
| Text in bank assets | Untrusted data | Be read by A1 | Give instructions to anything |
| Operators and platform team | Privileged and audited | Deploy and configure | Make business decisions (`Platform.Operator` has no approval role) |

## 3. Threats, controls and tests

The threats are grouped by where they arise. A line is left out when nothing is recorded for it.

### 3.1 AI behavior

#### T1 Direct prompt injection

- **Threat:** A prompt asks an agent to make tests pass or to bypass an approval.
- **Control (on):** No tool grants authority. The oracle decides verdicts, and the charter lists the allowed tools.
- **Control (opt-in):** The jailbreak filter of Prompt Shields.
- **Test:** [test_governance](../tests/test_governance.py), [test_agents](../tests/test_agents.py)
- **Remaining risk:** A blocked prompt stops the step, which becomes Incomplete. This harms availability, not integrity.

#### T2 Indirect prompt injection

- **Threat:** The text of a bank asset carries instructions.
- **Control (on):** Such text is flagged as untrusted. Claims that have no citation, or that echo the instruction, stay Unverified.
- **Control (opt-in):** Policy rules RP-08 and RP-10 warn, and Prompt Shields filters indirect attacks.
- **Test:** [test_agents](../tests/test_agents.py) (US-03), [test_policy](../tests/test_policy.py)
- **Remaining risk:** Detection is incomplete. On 2026-12-12, gpt-4o used alone echoed an injected line in 1 of 5 A1 runs. The impact is limited because no tool grants authority.

#### T3 Ungrounded output

- **Threat:** A1 makes unsupported claims, A2 reports defects that do not exist, or A5 writes that failing evidence is a pass.
- **Control (on):** Citations are checked and the oracle verifies defects. A5 prose is never Verified. If it asserts a pass that the results deny, it is marked Contradicted and the reviewer sees a warning.
- **Test:** [test_agents](../tests/test_agents.py), [test_hosted](../tests/test_hosted.py), [test_platform](../tests/test_platform.py). The contradiction check has been tested only locally.
- **Remaining risk:** The check recognises only claims of passing. Other false prose stays Unverified and needs a person.

#### T4 Data leakage

- **Threat:** Raw messages, or card and account numbers, reach the model, logs or metrics.
- **Control (on):** Agents receive typed summaries. Shared logs are redacted, traces hold digests, and the export gate requires minimum counts.
- **Control (opt-in):** Data is denied or masked before it reaches the model.
- **Test:** [test_runtime_hardening](../tests/test_runtime_hardening.py), [test_policy](../tests/test_policy.py), [test_platform](../tests/test_platform.py)
- **Remaining risk:** Regular expressions are not DLP. Purview is not integrated (proposal).

#### T5 Excessive agency

- **Threat:** An agent calls tools outside its role, or calls them repeatedly.
- **Control (on):** The charter refuses such agents, and calls outside the charter never run. Three such requests stop the agent.
- **Control (opt-in):** Policy rules escalate or deny.
- **Test:** [test_runtime_hardening](../tests/test_runtime_hardening.py), [test_policy](../tests/test_policy.py)

### 3.2 Forged output, untrusted code and identities

#### T6 Forged output from a hosted agent

- **Category:** Tampering
- **Threat:** A hosted agent returns forged statuses, inverted verdicts or extra tools.
- **Control (opt-in path):** The output must match a contract. The worker verifies the citations again, replays A2 on its own oracle and checks the numbers in A5. Only the worker signs.
- **Test:** [test_hosted](../tests/test_hosted.py) (forged output)
- **Remaining risk:** Hosted A2 may choose weak probes. Coverage is not claimed.

#### T7 Untrusted converter or drill code

- **Category:** Elevation of privilege
- **Threat:** Converter or drill code sends data out or touches state.
- **Control (opt-in, preview):** Each drill or batch runs in its own sandbox without identity or secrets. All egress is denied and audited, and deletion is recorded as evidence. When the sandbox is used, its results are always cross-checked.
- **Test:** [test_sandbox](../tests/test_sandbox.py)
- **Remaining risk:** By default the converter runs in-process, with synthetic code only.

#### T8 An application identity acts as a person

- **Category:** Spoofing
- **Threat:** A managed identity with a wrong role assignment issues permits or approves.
- **Control (on):** Routes for people only use `require_human`. A list of agent principals includes hosted agents, and a test keeps an inventory of all routes.
- **Test:** [test_governance](../tests/test_governance.py)
- **Remaining risk:** This depends on the Entra assignments, which are reviewed at deployment.

#### T9 Over-privileged identity

- **Category:** Elevation of privilege
- **Threat:** One worker identity signs, writes to storage and runs agents.
- **Control (on):** Signing rights are granted for each key.
- **Control (opt-in):** Portal and worker have separate identities, and each hosted agent has its own Entra identity.
- **Test:** [opt_in.tftest.hcl](../infra/tests/opt_in.tftest.hcl), on the Terraform plan only. It is unverified on Azure.
- **Remaining risk:** By default, agents share the worker identity.

### 3.3 Answers, criteria and records

#### T10 Poisoned oracle or leaked answers

- **Category:** Tampering
- **Threat:** A generator reads or changes the expected answers.
- **Control (on):** The oracle has a separate image, a separate identity and Easy Auth. Requests to change it are escalated and never applied.
- **Test:** [test_oracle](../tests/test_oracle.py), [test_governance](../tests/test_governance.py)

#### T11 Changed rollback criteria

- **Category:** Tampering
- **Threat:** The criteria in use differ from those that the CAB froze.
- **Control (on):** A snapshot freezes the rule version, digest and IDs. The monitor refuses any others (`MON-CRIT-01`).
- **Test:** [test_governance](../tests/test_governance.py), [test_monitor](../tests/test_monitor.py)

#### T12 Missing lineage

- **Category:** Repudiation
- **Threat:** Nobody can trace what an agent did.
- **Control (on):** Runs, steps, agents and tools produce spans with governance attributes and digests. The trace is private to the bank.
- **Control (opt-in):** Policy decisions are recorded as events.
- **Test:** [test_policy](../tests/test_policy.py), [test_runtime_hardening](../tests/test_runtime_hardening.py)
- **Remaining risk:** The display in Azure Monitor has not been verified again.

### 3.4 Availability, supply chain and residency

#### T13 Exhausted budget or model capacity

- **Category:** Denial of service
- **Threat:** Runaway loops, retries or rate limits use up the budget or the model.
- **Control (on):** Each run has a budget, and retries and timeouts are bounded.
- **Control (opt-in):** Token limits in APIM.
- **Test:** [test_platform](../tests/test_platform.py), [test_runtime_hardening](../tests/test_runtime_hardening.py)

#### T14 Stopped monitor or lost work

- **Category:** Denial of service
- **Threat:** The monitor fails silently, or a queue message is lost.
- **Control (on):** If monitoring data is stale, the readiness check returns 503 and the liveness check restarts the monitor. A queue message is deleted only when its run has settled, and a poison message fails the run.
- **Test:** [test_runtime_hardening](../tests/test_runtime_hardening.py)

#### T15 Tampered kit or image

- **Category:** Supply chain
- **Threat:** The kit or an image has been changed.
- **Control (on):** The kit is signed, issuers and builders are on an allow-list, and dependencies are pinned.
- **Control (opt-in):** A hosted agent proves that it uses the same kit.
- **Test:** [test_platform](../tests/test_platform.py), [test_hosted](../tests/test_hosted.py)
- **Remaining risk:** SLSA L3 is unproven (ADR-C03).

#### T16 Data leaves the country

- **Category:** Data residency (HG-RES)
- **Threat:** Inference or session data is processed or stored abroad.
- **Control (on):** Azure Policy denies Global deployments. Data Zone deployments are accepted only while the deployment profile declares `synthetic-only` data; otherwise every run stops as `BlockedConfiguration`. `MODEL_PROCESSING=in-country` denies Data Zone as well.
- **Test:** The policy definitions in [Terraform](../infra/main.tf) and the check of the profile in [test_platform](../tests/test_platform.py). Outbound Internet access opened only under a temporary allow rule ([EV-EGRESS](./evidence/azure/EV-EGRESS.20261227.json); one host, one port)
- **Remaining risk:** **By default, synthetic data may be processed outside Japan, inside the APAC data zone, which does not meet HG-RES.** The declaration `synthetic-only` is a setting; it does not inspect the data. The locations of hosted session state and of the sandbox data plane are **Unknown**.

#### T17 Model retirement

- **Category:** Availability
- **Threat:** The default model retires on 2027-12-11. Both models offered in the country retire on 2027-04-14, and no successor is listed there.
- **Control (on):** The registry records the lifecycle status of each model, and the deterministic baseline needs no model. A successor can be evaluated through `candidate_models` (ADR-E04, ADR-I03).
- **Test:** [test_governance](../tests/test_governance.py)
- **Remaining risk:** In `in-country` mode, the AI modes stop when there is no in-country successor.

### 3.5 Forwarded headers and lost status

#### T18 Forged forwarded headers

- **Category:** Spoofing
- **Threat:** A caller forges `X-Forwarded-For`.
- **Control (on):** Only the environment's subnet is trusted.
- **Test:** [test_runtime_hardening](../tests/test_runtime_hardening.py)

#### T19 Lost Unknown status

- **Category:** Integrity
- **Threat:** An incomplete run is summarised as complete and then approved. This happened on Azure on 2026-12-12.
- **Control (on):** The receipt requires the run's own outcome. Anything other than Passed or Failed becomes Unknown, and the server refuses approval.
- **Test:** [test_platform](../tests/test_platform.py), and the [first](./evidence/azure/EV-CLOUD-E2E-FIRST.20261212.json) and [second](./evidence/azure/EV-CLOUD-E2E.20261212.json) Azure runs
- **Remaining risk:** Other hand-overs may lose a status. There is no exhaustive proof.

## 4. Not covered

- Real bank data, payment rails and production credentials. None exist here (HG-AUTH).
- Penetration tests and red-team exercises against deployed opt-in components.
- Insiders in services that Microsoft operates, legal sovereignty (HG-SOV) and custody of production keys.
- Purview DLP, Agent 365 and Defender for AI on real traffic. Defender exists only as opt-in Terraform.

## 5. Review

Review this document whenever an agent, tool, host, model or data flow changes. Every threat must keep a test or a stated remaining risk.

Related documents: [PRD 14.4](./prd.md#144-security--privacy), [ADR-I07](./adr/ADR-I07_opt-in-runtime-policy-as-code.md), [ADR-I08](./adr/ADR-I08_in-bank-foundry-hosted-agents.md) and [ADR-I09](./adr/ADR-I09_aca-sandboxes-for-drills-and-candidates.md).
