# Implementation comparison: minimum configuration and conditional extensions

English | [日本語](./implementation-approach-comparison.ja.md)

This comparison is for architects who want to know why the system is built the way it is, and when a different choice would be right. It compares five ways, A to E, to build a verification system for a fictional alliance of banks in the Asia-Pacific region. Japan serves as a reference scenario.

The recommendation is option C with a few additions: manage test kits, rules and evaluations as code, and add execution inside each bank, continuous monitoring and a lightweight approval UI. Other products are added only when a need has been shown.

**Status:** as of 2026-11-02 (first issued 2026-10-27). This is a design comparison. At that date, implementation, measurement and customer approval were incomplete. Requirements are in the [PRD](../prd.md). Shared status and limitations: [documentation index](../README.md#terminology-and-limitations).

## 1. Executive summary

**Build a minimum configuration around the principle of option C. Moving on to option E later is not mandatory.**

The reasoning has four steps:

1. The scenario sets conditions that no advantage can outweigh. Bank details stay in the bank, only authorized metrics are shared, and the product has no authority over production payments ([section 2](#2-what-is-compared-and-the-criteria)).
2. Option A as proposed conflicts with those conditions, because it collects bank details centrally. Options B, D and E can be useful, but the need for them, their cost and their suitability have not been confirmed ([section 4](#4-comparison-and-decisions-for-ae)).
3. Option C provides review, reproducibility and provenance. It lacks continuous monitoring, a decision UI and execution inside the bank. The proposal fills these gaps with a few components ([section 5](#5-why-option-c-was-chosen-and-what-would-change-the-choice)).
4. This is a design judgement, not a measured ranking. Each component therefore has a stated condition that would justify a change.

In this configuration, AI looks for evidence, runs additional checks and explains results. Deterministic controls decide verdicts, authority, what may be shared and whether an approval is valid. The details of member banks stay inside the bank. The centre handles only authorized metrics and the information needed to control decisions.

[ADR-001](../adr/ADR-001_minimum-configuration-centered-on-c.md), an architecture decision record, holds the adopted decision. [ADR-E06](../adr/ADR-E06_evidence-gated-staged-rollout.md) holds the staged adoption. This document keeps the comparison behind them.

### Conclusions that were withdrawn

The first edition reached three conclusions that are now withdrawn: “E ranks first in every profile”, “an existing harness makes it fastest” and “Japan meets sovereignty”. Four faulty premises had driven the outcome:

- It relied on assets that nobody had verified.
- It assumed that every option needed Fabric.
- It used assumed reduction rates.
- It judged sovereignty by domestic processing alone.

The arithmetic was not wrong. The correction concerns the premises of the comparison.

## 2. What is compared, and the criteria

The five options differ in where the work runs and which platform is at the centre: a central managed service (A), infrastructure inside the bank (B), assets managed as code (C), low-code tools (D) or a specialized platform for each role (E).

**First criterion: the hard gates.** [PRD 14.2](../prd.md) defines five conditions, identified by HG:

- **HG-RES:** processing and related activities stay in the country.
- **HG-LOCAL:** execution takes place inside each bank, isolated from the others.
- **HG-SHARE:** only anonymized information is shared.
- **HG-AUTH:** there is no authority over production.
- **HG-SOV:** operations are under sovereign control.

A condition that has not been confirmed does not count as passed, and a high score elsewhere cannot make up for it. The hard gates are separate from the adoption gates G0–G5 in [section 7](#7-costs-adoption-gates-and-evidence).

**Second criterion: the same job.** Options are comparable only if they are judged on the same scope. The following conditions apply to all of them.

| Common condition | Caution when comparing |
| --- | --- |
| Five roles, an independent oracle (the checker that decides pass or fail), an identical kit and a profile for each bank | Keep Copilot as a development tool separate from the product's agents |
| No authority to operate production payments | A person's approval alone is not a reason to add production APIs to this product |
| Originals and detailed evidence stay in the bank | An option that centralizes details violates the scenario constraints, even within the country |
| Monitoring, approvals and evidence are mandatory | Do not treat an option that has only CI as equally complete as an end-to-end option |
| The same mandatory cases, quality and unit of acceptance | Do not inflate benefits with the number of generated tests or an arbitrary reduction rate |
| The country has not been selected | Availability in Japan, Japanese law and the Zengin timeline are not requirements for the whole region |

**Third criterion: operation and value.** Among options that can meet the conditions, compare the work to operate them, how faults are isolated, reproducibility, added cost and portability. [Section 6](#6-repeating-the-comparative-evaluation) explains how to do this again once data is available.

## 3. Requirements derived from public cases

Past payment migrations add requirements for validation and operation. They are identified by MR and derived from the [case research](payment-rail-cases.md), which describes the systems named below. The scenario does not state them word for word. Each one applies only within the limits given in the table.

| ID | Requirement | Basis and limits | PRD |
| --- | --- | --- | --- |
| MR-01 | Each bank completes its tests before the migration moves on | ECB and Fedwire. The denominator includes every target; unfinished ones are not left out | US-05/06/13/14 |
| MR-02 | Rehearse the procedures and the staffing | ECB and UK. The MVP is a simulation and does not prove production staffing | US-10/11, chapter 12 |
| MR-03 | Define in advance the points of return, the irreversible points and how to recover forward | Fedwire and CHATS. This is not a general rule that every transaction after cutover is irreversible | US-14–16 |
| MR-04 | Manage readiness to receive, the waves of sending banks and the calendar | Australia and others. It assumes that the rail permits migration in phases | US-13, 12.2 |
| MR-05 | Detect missing information, and keep it recorded and available for inquiry | Swift and CHAPS. This scenario does not copy original messages to the centre | US-06/07 |
| MR-06 | Test failure of both sides, common causes and fallback capacity | Zengin and ECB. Startup time alone is not enough to pass | US-10/11 |
| MR-07 | Analyze the impact on settings and tables that did not change | Zengin. A dependency that cannot be analyzed is not recorded as “none” | US-03/04 |
| MR-08 | Keep the evidence for old/new comparisons, drills and readiness | UK and Fedwire. Verifying integrity is different from acceptance by a person | US-17/18 |
| MR-09 | Change the messages and the core system separately | UK and Canada. If both must change together, review the reason for the exception and extra controls | 3.3, 12.2 |
| MR-10 | State who is responsible for keeping and retiring the old rail | P27, NPA and BECS. The alliance may not be free to change an operator's deadline | 12.2, US-16 |
| MR-11 | Monitor adoption, rejections, inquiries and freshness of data | Australia and others. Keep details in the bank separate from aggregates that may be published | US-12/13/15 |
| MR-12 | Manage suppliers, subject-matter experts and their substitutes | Zengin and P27. The more products are used, the more the management burden must be assessed | 4.2, 12.1 |

## 4. Comparison and decisions for A–E

The table gives the result. The reasons and conditions follow.

| Option | Strength | Decision | Research |
| --- | --- | --- | --- |
| **A: managed centralization** | Hosting, identity and state can be delegated | Not adopted in its centralized form | [Q01](./Q01_azure_agent_platform.md) |
| **B: in-bank edge** | Suits disconnected operation and constraints on who operates the system | Conditional candidate for exceptional requirements | [Q02](./Q02_sovereign_hybrid.md) |
| **C: Migration-as-Code** | The supply chain and regression tests can be reproduced | Principle adopted as the core | [Q03](./Q03_github.md) |
| **D: low-code business** | Entry points for users, notifications and records management | Not the core of the MVP | [Q04](./Q04_m365_copilot_studio_purview.md) |
| **E: role-specific hybrid** | Specialized components may meet individual requirements | Only the elements that are needed, each under conditions | [Q05](./Q05_fabric.md), [ADR-E07](../adr/ADR-E07_single-decision-authority.md) |

### Option A: managed centralization

The alliance would process bank details centrally with hosted agents. Collecting those details at the centre does not meet HG-LOCAL or HG-SHARE, and using a domestic region does not solve this.

The objection is to centralizing, not to hosted agents. They remain a candidate inside each bank's boundary. Compare them with self-hosting on where data is processed, how state is stored, recovery from failures, quotas and cost.

### Option B: in-bank edge

Each bank would run the kit, the models and the evidence store on its own infrastructure, such as Azure Local. This is a candidate if a bank must operate while disconnected or restrict who operates the system.

It still needs management communications, an update path, keys, hardware, GPUs and staff. Being on-premises does not by itself guarantee sovereignty or quality. Choose KAITO or Foundry Local for its supported configurations, support and model quality. A name or GA status alone is not a reason.

### Option C: Migration-as-Code

Kits, rules, evaluations, change review and provenance are managed as code. This is the core of the recommendation, with clear limits:

- CI does not replace continuous monitoring or the decision UI of the change board (CAB).
- Copilot as a development tool does not amount to a business agent.

CI for synthetic assets must therefore be separate from the runtime inside the bank, and lightweight monitoring and approval must be added. No existing Python harness could be confirmed when this was written, so the implementation had to be new. GHE.com, ARC and AKS are not required for the MVP.

### Option D: low-code business

Copilot Studio, Teams, Power Automate and Purview would carry the business process. Large-scale testing and fault injection can be combined with an external execution platform, so this option is not “impossible”.

It is not the core of the MVP because several points remain to be compared:

- whether the processing locations of the planner, connected models, connectors, storage and audit are suitable
- the total cost (TCO), including the external execution platform
- how versions are pinned, approvals are revoked and duties are separated

A Japanese environment location does not by itself prove that generative AI is processed in the country.

### Option E: role-specific hybrid

This option combines in-bank PaaS or edge, GitHub, an IT service management system (ITSM), Microsoft 365 and Fabric, each for its own role. Every element added brings more integration, authorization, common failures, cost and operating responsibility.

Two elements need particular care. Evaluating alerts a second time in Fabric does not help if both evaluations miss the same input or apply the same wrong rule. An ITSM is worth adopting when it becomes the single authority for decisions, and Pipelines must not become a second one.

## 5. Why option C was chosen, and what would change the choice

**Why C.** The product's main job is to run the same tests at every bank and to show later which version produced which result. Managing kits, rules and evaluations as code serves that job directly. What C lacks is added with a few components that run inside the bank or handle only authorized information. The other options start from a platform whose central use conflicts with the scenario (A), or whose need, cost or suitability has not been confirmed (B, D and E).

**What this choice costs.** Authorization, state, revocation and monitoring have to be built and maintained as custom parts. A simple configuration is not automatically a safe one ([ADR-001](../adr/ADR-001_minimum-configuration-centered-on-c.md)).

**What the MVP contains, and when to add more.** The MVP column summarizes [ADR-001](../adr/ADR-001_minimum-configuration-centered-on-c.md) and the choices in the PRD when this comparison was written. The right-hand column gives the condition that would justify a further component.

| Area | MVP | Condition for adding a component |
| --- | --- | --- |
| Runtime | .NET and Agent Framework, Container Apps and Jobs | The operating benefits of hosted agents are demonstrated, with boundaries and cost included |
| Verdict and state | Independent oracle, SQL, explicit state machine | Distribution or long waits add complexity: compare Durable and similar products |
| Evidence | In-bank Blob, signatures, independent review | Retention or submission work requires it: choose WORM, HSM, Purview or similar |
| Monitoring | Deterministic engine, independent of the LLM | An independent evaluator reduces missed detections by more than its cost and operating work |
| Decisions | Lightweight UI, decisions tied to a version in central SQL | Integration with an existing ITSM reduces duplicate administration |
| Distribution | CI for nonconfidential kits, domestic container registry (ACR), verification by the consumer | Kubernetes becomes necessary: add GitOps or similar |

The runtime row is no longer current. The implementation uses Python ([ADR-I01](../adr/ADR-I01_python-uv-and-terraform-azd.md)) and the Copilot SDK in place of Agent Framework ([ADR-I10](../adr/ADR-I10_shared-copilot-sdk-harness.md)).

**What would change the recommendation itself:**

- If a baseline without AI reaches the same quality with the same effort, reduce the AI roles.
- If no suitable domestic model exists, choose inference inside the bank, a smaller scope or stopping. Do not fall back to a model abroad.

Deciding not to add a product also counts as success.

## 6. Repeating the comparative evaluation

1. Apply the hard gates first, and state which conditions are unconfirmed.
2. For the same business scope, compare quality, operating burden, fault isolation, reproducibility, added cost and portability.
3. If you score the options, record the observations, the people responsible, the scale and the weights beforehand. A subjective score is not a measurement.
4. Show how complex each configuration is, and how sensitive the result is to factors that were not estimated or verified. The number of services is not a quality score.
5. There is not enough data at present. Do not republish rankings with decimal places that rest on weak evidence.

## 7. Costs, adoption gates and evidence

**Costs.** [Q08](./Q08_pricing_cost_inputs.md) reproduces old assumptions. It is not a budget for the MVP. Its manual-testing baseline was calculated backwards from USD 20 million, so it is not independent evidence of return on investment.

**Adoption gates.** Adoption follows the gates in the PRD: G0 (premises) → G1 (deterministic foundation) → G2 (end-to-end MVP) → G3 (measurement and acceptance) → G4 (pilot in the actual environment) → G5 (production waves). [ADR-E06](../adr/ADR-E06_evidence-gated-staged-rollout.md) is the authority. This document does not claim that any gate has been passed. Adding a product is a separate change that needs its own review. It is not a reward for passing a gate.

**Evidence.** A design alone proves neither that the end-to-end flow works nor that the limits on autonomy hold. The [validation plan](../validation.md) and the [evidence index](../evidence/README.md) connect the original records to the explanations. The [design guide](../design.md) is the document to read on its own. The volume of the PRD and research does not replace evidence from a real project.

## 8. Sources and unconfirmed issues

- [Research-note index](./README.md): which primary sources were checked, and what could not be retrieved or verified.
- [ADR index](../adr/README.md): design decisions, alternatives and conditional extensions.
- [Case research](payment-rail-cases.md): the sources behind the MRs, with the values, regimes and limits of each case.
- [PRD appendix C](../prd.md): the authoritative list of unknowns, F-01–F-05.

The earlier notes R01–R09 and N01–N12 no longer exist. Do not keep links or unresolved IDs that point to them as if they were verified evidence. GA dates, retirement dates and plans for domestic availability that the remaining sources do not support are not reasons for adoption. Check them before adoption.
