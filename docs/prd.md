# PRD: migration and resilience verification factory for a regional-bank alliance

English | [日本語](./prd.ja.md)

This document states what the verification factory must do and what must be true before anyone accepts its results. It is for the alliance and bank staff who approve the scope, the engineers who build and test the product, and the reviewers who check a claim against a requirement.

The proposal is that every bank verifies its own gateway build, in its own domestic environment, with one shared test kit. Fixed rules decide pass or fail, and people approve. The first version covers two fictional banks and synthetic data. Moving real money, running a production cutover or rollback, and certifying a payment rail are out of scope ([3.2](#32-out-of-scope)).

| Item | Value |
| --- | --- |
| Version | 0.7 (created 2026-10-29, revised 2026-11-25) |
| Scope | A fictional regional-bank alliance that is modernizing its payment rail. The design is APAC-wide, and the domestic rules of the selected country apply |
| MVP | A first (0→1) reference with two fictional banks, synthetic data, conversion of representative transfers and status responses |
| Status | Proposed requirements and decisions. This is neither rail certification nor proof of legal compliance |

**Status (2026-12-23):** the product is a synthetic reference MVP. The current design ran on Azure on 2026-12-12 with the verdict fail, and acceptance is still open. The [documentation index](./README.md#terminology-and-limitations) keeps the shared limitations.

**How to read this document.** `[Given]` marks an assumption from the scenario brief. `[Proposal]` marks a design choice or a target. If an older research note or ADR states a different requirement, this PRD applies. Being documented, implemented, measured, accepted and published are five separate states, and none of them implies the next.

| ID | Meaning | Where |
| --- | --- | --- |
| US | User story, with acceptance criteria (AC) | [7.5](#75-p0-user-stories), [7.6](#76-p1p2-user-stories) |
| UC, NFR | Use case, nonfunctional requirement | [7.7](#77-main-use-cases), [7.8](#78-nonfunctional-requirements) |
| MR | Requirement derived from public payment-rail cases | [Appendix A](#appendix-a-mr-01mr-12-traceability) |
| G, HG | Stage gate, hard gate for data and authority | [10](#10-roadmap--milestones), [14.2](#142-infrastructure--cloud) |
| DEC, F | Decision made, open item | [Appendix C](#appendix-c-decisions-unknowns-and-limitations) |
| A1–A5 | The five AI agent roles | [14.1.6](#1416-autonomy-and-execution-control) |
| ADR | Architecture decision record, for example ADR-A03 or ADR-I07 | [ADR index](./adr/README.md) |

## Implementation status and gaps

**The reference implementation exists and has run on Azure, but the MVP has not been accepted.** The synthetic two-bank [implementation](../README.md) was deployed to Japan East with azd and Terraform twice: version 0.3 on 2026-11-02, and the current design on 2026-12-12. In the second deployment one account held every role. Neither deployment supports a claim about a real bank. The [evidence index](./evidence/README.md) holds the records.

**A defect was found on 2026-12-12 and has been fixed.** An incomplete run could be shared as Ready, which violates NFR-12. In addition, the default configuration now refuses a catalogue review by the person who requested the run, and the `LEGACY_EXPERT_UPN` setting assigns the expert role.

The table lists the changes since the first deployment, newest first. Opt-in features leave the default behaviour unchanged, and they were switched off in the 2026-12-12 deployment.

| Date (version) | What changed | Related |
| --- | --- | --- |
| 2026-12-23 (local only) | A5 text that asserts a pass is marked `Contradicted` if the results deny that pass. Monitoring shows each response option as available or unavailable | US-17, US-16 |
| 2026-11-28 | `understanding-only` and `drill-only` run one stage and produce no readiness package. Only `bank-regression` runs the full flow. A refusal at preflight survives a restart | US-01, US-02, US-19 |
| 2026-11-25 (0.7) | The evidence lifecycle was defined | [7.1](#71-terms), US-04, US-17, US-18, US-19 |
| 2026-11-24 (0.6) | A harness based on the Copilot SDK replaced Agent Framework | ADR-I10, [14.1.7](#1417-company-configuration-and-a-shared-execution-harness) |
| 2026-11-07 (0.5) | Opt-in: hosted agents, Azure Container Apps (ACA) sandboxes (preview) and identity controls. Always on: hardening of the agent runtime. The [threat model](./threat-model.md) was added | ADR-I08, ADR-I09, [14.1.6](#1416-autonomy-and-execution-control) |
| 2026-11-06 (0.4) | Controls that the customer ranks as priorities, human-only actions and a charter enforced in code. Opt-in: a runtime policy, an API Management (APIM) gateway and Defender for AI | US-05, US-10, US-14, US-15, US-21, [14.1.6](#1416-autonomy-and-execution-control), ADR-I07, ADR-A03 |
| 2026-11-02 | Approval expiry, receipts, monitoring, run budgets, recovery after a commit, and evaluators | None listed |

Both approved models retire on 2027-04-14.

**The following work is still open.** The thresholds have not been relaxed. See the [validation plan](./validation.md) for details.

- A rehearsal with people.
- Independent acceptance by a customer and an auditor.
- The effort measurement for US-20.
- The independent safety gates and unused datasets for US-21.
- Publication.

## 1. Intro & Goal

Regional banks have to modernize a shared payment gateway under difficult conditions. Knowledge of the old system is concentrated in a few people, each bank has its own specifications, regression testing is manual, and the fallbacks have not been tested. A failure affects many banks and their customers.[C1]

The product **produces reproducible verification and traceable evidence for migration decisions in each bank's domestic environment**. It is not a payment rail, a core banking system or a coding agent.

- `[Given]` The goals are a 70% effort reduction, a proven fallback at every bank, no cutover incident that customers can see, and evidence that is accepted the first time. The MVP alone does not achieve them.[C1]
- `[Proposal]` The product follows approach C of the comparison: kits, rules and evaluations are kept as code. It adds execution on domestic Azure, continuous monitoring and a light approval UI. It does not adopt every product in approach E.[R2][R3]
- `[Proposal]` Two fictional banks go through understanding, testing, drills, human decisions with monitoring, and evidence. Rules decide pass or fail, and LLMs do not.

## 2. Product Vision

**Mission:** move migration risk from a few experts into knowledge that can be verified and decisions that are made together.

**Vision:** every bank uses an identical kit, shows its readiness without exporting secrets, and proceeds on evidence.

Three rules take precedence over convenience. The product has no authority over production, an unknown state is never treated as normal, and bank details are not centralized.

The design follows five principles.

- **Keep the verdict separate from the explanation.** Text written by an LLM never turns a fail into a pass.
- **Restrict authority by mechanism.** A prompt is not an access control.
- **Preserve what is unknown.** Missing, unperformed, ungrounded and failed work must not be reported as zero, normal or successful.
- **Move results and leave details in place.** Source code, records and evidence stay in the bank.
- **Demonstrate on a small scale.** Extend the product only when outcomes and operability justify it.

## 3. Value Proposition

### 3.1 In Scope

**Decision boundary:** a test covers one bank's configured build. An approval covers a wave: a group of participants on one frozen snapshot. A reviewer can accept an accurate record of a failed test. That acceptance does not change the verdict, and it does not make the wave eligible for approval. Even an approved snapshot grants no right to operate the rail.

- Two independent fictional banks, Bank-A and Bank-B, in one assumed country. Inputs, legacy assets, faults and monitoring events are fabricated.
- Conversion from a synthetic legacy format to pacs.008, and technical acceptance or rejection through pacs.002.
- Five agent roles, deterministic verification, simulation, human approvals, evidence and measurement. One kit serves all banks through bank configuration, and source forks per bank are not the default.
- Requirements, acceptance criteria, a minimum architecture, an implementation strategy and the gates before production.

### 3.2 Out of Scope

- Transfer, clearing or settlement of real funds, real rails, customer data and actual messages.
- Replacement of core systems or payment engines, general COBOL analysis, and any guarantee that arbitrary legacy languages are understood.
- Automated cutover, rollback or fault injection in production.
- Certification for every APAC jurisdiction or for a specific rail, and guarantees of a real bank's RTO or RPO.
- Mandatory use of Fabric, a real ITSM, Teams, Azure Local, AKS or multiple ledgers from the start.
- Creation of code, IaC or cloud resources as part of writing this document.

## 4. Who's it for?

### 4.1 Primary personas

The users are pilot staff in the alliance and its banks. Consumers do not use the product.

- **Bank migration leads** must verify every local difference, although procedures are undocumented and tests have to be repeated.
- **The alliance PMO and the change advisory board (CAB)** must let only prepared, fixed subjects proceed, although versions and criteria do not match between banks.
- **Bank operations and audit** must inspect drills, integrity and the reasons for acceptance independently, instead of relying on paper procedures.

### 4.2 Roles, permissions and responsibilities

| Role | Authority | Responsibility |
| --- | --- | --- |
| Bank administrator | Profiles, users, sharing policy | Approve processing and data classification |
| Legacy expert | Review grounded drafts and business rules | Promote hypotheses to confirmed specifications |
| Migration tester | Tests and diagnosis for the bank | Mandatory cases and expectations |
| Resilience specialist | Issue and revoke SimPermits, confirm cleanup (not for their own runs) | Drill scope, recovery targets |
| Alliance PMO | View readiness based on permitted metrics | Waves, unknowns, external dependencies |
| CAB approver | Approve, reject or hold fixed subjects, with a quorum of distinct members (MVP: 2) | Decide on progression and production, which are executed outside the product |
| Bank auditor | Verify, accept or return the bank's details | Check the grounding independently |
| Platform/AI operator | Runtime, evaluations, incidents | Availability, budget and changes, but never business approval |

Duties are separated by these rules.

- The requester cannot be the final approver.
- The issuer of a SimPermit, the permit for a simulated drill, cannot be the person who requested the run.
- Human-only actions refuse agent and application identities, even if a role was assigned to them by mistake.
- The PMO and other banks never read a bank's raw data.
- Switching roles in the UI is not segregation of duties.

### 4.3 Usage environment

`[Proposal]` People use an authenticated web UI in desktop Edge or Chrome, and can operate it with the keyboard. A CLI uses the same APIs for reproduction and CI. The MVP has no mobile UI.

## 5. Why build it?

Public [payment-rail cases][R1] (R1) show failures that this product should prevent. Each lesson leads to a requirement, and [Appendix A](#appendix-a-mr-01mr-12-traceability) traces them.

| What happened | Cases | What the product must therefore do |
| --- | --- | --- |
| Unchanged tables and shared components broke | Zengin | Include them in the inventory, in addition to source code |
| Only part of the users had tested, and go-live was delayed | ECB T2[P1] | Put mandatory conditions for each bank in the Go/No-Go decision |
| Both redundant sides failed | Zengin, ECB | Drill common causes, capacity and recovery deadlines |
| Messages that were valid against the XSD lost data | Swift, CHAPS, Australia | Verify semantics, loss and queryability |
| Scope grew until the programme stalled | P27, NPA | Define stages that have value on their own, with stop conditions |
| Message and core systems changed together, which compounded the risk | UK, Canada | Separate the units of change and the waves |

These are lessons and not APAC rules. Expectations that are specific to a rail still need domain experts.

## 6. Competitors & Market

**Decision: build on approach C (Migration-as-Code) and add only the minimum of domestic Azure execution, monitoring and approvals.** AI is used only on top of deterministic foundations, and only where it improves discovery or coverage. The other approaches have these roles.

- **Manual work and deterministic CI** remain the baselines for comparison.
- **A (centralized)** is used only for components that fit the domestic and in-bank boundaries.
- **B (edge)** is used only where operation without a connection is required.
- **D (low-code)** is not the execution platform.
- **E (hybrid)** is an optional target.

The [implementation-approach comparison][R2] (R2) contains the comparison, scores and TCO. It includes assumptions about Japan and about scale, so it is not a ranking for APAC.

Reassess the decision in these situations.

- The benefit over the no-AI baseline is not confirmed. In that case, restrict the AI roles.
- Models, evaluation or storage are not feasible within the country. In that case, relocate, run inference in the bank or reduce the scope. Never fall back to another country automatically.
- Approval and resumption become more complex. In that case, compare the Durable Extension.[P10]
- Measurements of the single monitor show a need. In that case, evaluate Fabric or duplicate monitoring.

Add a product only if there is an unmet requirement, a way to measure the improvement, a known incremental cost, an owner and an exit condition.

## 7. What is it?

### 7.1 Terms

| Term | Meaning |
| --- | --- |
| Kit | A versioned OCI artifact with code, validators and a specification manifest |
| Bank profile | A bank's differences, cases and permit settings. Confidential parts stay in the bank |
| Oracle | The independent validator that decides pass or fail. It is built from approved specifications, rules and independent expectations |
| Case pass | A case with the expected result, including the expected rejection of invalid input |
| Readiness | A business assessment of mandatory tests, drills, evidence and approval |
| Wave | A fixed set of banks, changes, rules and evidence. Simulated in the MVP |
| Shared receipt | A signed set of authorized metrics and readiness, taken from results that the bank has verified |
| SimPermit | A permit fixed by a person: simulation environment, faults, limits and validity |
| Approval snapshot | The fixed version that the CAB decides on: subject, participants, receipts and rules |
| Evidence package | Originals, versions, history, a map from claims to their grounding, and a signed manifest |
| Complete/pass | Completed execution is not the same as qualification |

**Evidence, readiness and approval lifecycle.** US-04 and US-13 to US-19 share the following rules. The steps have no cyclic dependencies.

1. **Version binding.** Reviews, packages, receipts, snapshots and decisions are bound to exact versions and digests. These cover the catalogue, source and profile, kit, run state and rules, including the rollback criteria. If an input changes, a new completed run and a new review are required. An earlier approval or preflight never carries over.
2. **Expert review.** After A1 and before A2, the run waits for an immutable `LegacyExpert` review that belongs to that bank (`Approved` or `Returned`). Only `Approved` allows the run to resume. On resumption, the kit signature and digest, source and profile, review and permits are checked again. A changed `KIT.json` is rejected.
3. **Unknown is not success.** Evidence that is missing, stale, unperformed or unverifiable, or that has a broken reference, leads to `Unknown`, `Incomplete` or `NotReady`. Text written by A5 stays `Unverified` even when it has citations. LLMs never invent artifacts.
4. **Independent verification.** The check covers the full set of artifacts, including `catalog_review`. IDs, versions, registered bytes and signatures are checked against an independent source of trust. Integrity is not acceptance.
5. **Acceptance and return.** The auditor accepts the evidence or returns it with reasons. A resubmission takes the latest reviewed package as version v+1 with `supersedes`, and the history is kept.
6. **Receipts and revocation.** Receipts are issued only from evidence that has been accepted and validated again, and they contain only allow-listed content. A change, return, supersession, expiry or inconsistent restore revokes their applicability and the approvals that depend on them. Pending and failed retries are shown explicitly.
7. **Durability.** If A5 is interrupted, it reuses its deterministic package ID and its drafting budget. The package registration, Step and Outbox are committed atomically in SQL.
8. **Closure.** Closure is sealed separately, and the bytes of the readiness package do not change. Closure is `Incomplete` unless there is a current CAB quorum, frozen criteria, processed monitoring and no open alert. It issues no readiness receipt.

### 7.2 Customer journey

The journey has six stages. Each one advances only when its own evidence exists.

1. **Onboard:** check suitability and verify the kit.
2. **Understand:** an expert approves the baseline description of the old system.
3. **Verify:** independent verdicts produce evidence in the bank.
4. **Decide:** the CAB makes a decision that is bound to a version of fixed readiness.
5. **Monitor:** detection is deterministic, and people decide.
6. **Adopt:** results, cost and effort are reviewed independently.

### 7.3 Screens/features

| Screen | User | Display/actions |
| --- | --- | --- |
| Bank workspace | Bank staff | Profile, grounding, runs, verdicts, unverified areas |
| Drill results | Resilience specialist | Permits, failures, recovery, capacity, consistency |
| Wave readiness | PMO and CAB | Mandatory, missing and incomplete items, version; approve, reject or hold |
| Monitoring/decisions | Operations and CAB | Rules, breaches and missing data, recommendations, reversible points, decisions |
| Evidence review | Bank audit | Evidence, verification, gaps; accept or return |

No screen executes a production cutover or rollback. Details that a user is not authorized to see stay hidden everywhere, including in search, exports and errors. Section [13](#13-mockups) lists the UI rules.

### 7.4 Priorities and story interpretation

- **P0** is the end-to-end MVP with two fictional banks and representative messages.
- **P1** covers integration with real environments and stronger operations. It may become a condition for production.
- **P2** covers more messages, analytics and exceptional operations.

Each story states an outcome for a person. `EV-*` names a kind of evidence and not a file.

### 7.5 P0 user stories

#### US-01｜Register deployment and bank profiles

**Bank administrator:** verification must run only in authorized environments.
Depends on: none. Evidence: `EV-CONFIG`, `EV-ACCESS`. While the country is unselected, the product makes no claim of cloud compliance.

- AC1: A profile can be activated only if the country, the locations for storage, inference, evaluation, logs and restore, the allowed services and the rule versions all match the approved suitability records.
- AC2: If a location is missing, expired or prohibited, the state is `BlockedConfiguration` with a reason, and no AI starts.
- AC3: Users and run IDs of Bank-A are denied access to the settings and results of Bank-B, both at the API and in storage.

#### US-02｜Accept only correct kits

**Bank staff:** only verified kits may run.
Depends on: US-01. Evidence: `EV-KIT`. A valid signature does not show that the tests are correct.

- AC1: The digest, the approved issuer and build workflow, the version and the specification manifest are verified before execution.
- AC2: Tampering, an unauthorized issuer or version, or missing verification data stops execution, and the denial is logged.
- AC3: The bank configuration is applied explicitly, and the versions are recorded in the results.

#### US-03｜Understand message flows

**Legacy expert:** the description of the message flows must be grounded in the source.
Depends on: US-01, US-02. Evidence: `EV-CATALOG`, `EV-AGENT-TRACE`.

- AC1: Claims about input, transformation, output and exception paths are drafted from synthetic source code, configuration and procedures. Each claim names the version and location of its source inside the bank.
- AC2: Claims that are ungrounded or contradictory are marked `Unverified`. They are never promoted to specification automatically.
- AC3: Instructions found in the source are treated as data. They cause no transmission or write that is not allowed.

#### US-04｜Review impacts including unchanged components

**Legacy expert:** the dependencies must include unchanged settings, tables and shared components.
Depends on: US-03. Evidence: `EV-CATALOG`, `EV-REVIEW`. Related requirement: MR-07. The review follows the lifecycle in [7.1](#71-terms).

- AC1: The seeded dependencies from conversion to shared table to configuration are extracted, and unchanged nodes are shown.
- AC2: Dependencies that exist only at run time and missing documents stay unresolved. They are never reported as "no dependencies".
- AC3: Corrections by the expert are versioned separately from the drafts, and downstream tests name the version that they used.

#### US-05｜Generate bank-specific tests

**Migration tester:** tests must cover local differences and the defects that common tests miss.
Depends on: US-02, US-04. Evidence: `EV-SUITE`.

- AC1: From one kit and two profiles, common mandatory cases are distinguished from bank-specific cases.
- AC2: Each case has a rule ID, an input and an intent. The protected oracle sets the expected result.
- AC3: Candidates that are malformed, have no rule or exceed a limit are rejected or held. A plan that exceeds a limit is refused as a whole. Arbitrary code is not executed.

#### US-06｜Obtain LLM-independent verdicts

**Migration tester:** verdicts must be based on the specification and not on prose.
Depends on: US-05. Evidence: `EV-ORACLE`. The generator and the evaluator have separate file permissions.

- AC1: The XSD check, approved usage rules, business invariants and comparison of old and new results are recorded separately, each with its own verdict.
- AC2: Known mutations of an amount, currency or identifier fail even though the XML is valid. Explanations and regeneration never overwrite a verdict.
- AC3: A missing XSD or expectation, or a crash of the validator, results in `Incomplete` or `Error`, and never in a pass.

#### US-07｜Diagnose information loss

**Migration tester:** the diagnosis must show where data disappears.
Depends on: US-06. Evidence: `EV-LOSS`. Related requirement: MR-05.

- AC1: Overflow and unmapped fields are detected, with the path, the rule and a reference to the input inside the bank.
- AC2: Nothing is truncated without an explicit rule. Packing data into an unrelated field does not count as preserving it.
- AC3: Shared metrics, notifications and CI logs contain no lost values, originals or transaction IDs.

#### US-08｜Verify replay, duplicates and ordering

**Migration tester:** a request must be traceable through replay and delay.
Depends on: US-06. Evidence: `EV-REPLAY`.

- AC1: Identical retries, the same ID with different content, duplicate responses and reversed order are simulated and checked against the approved rules for duplicates and conflicts.
- AC2: By default, a retry is not a new payment. Business IDs are distinct from run IDs and attempt IDs.
- AC3: A forbidden regression of state and a mismatch between request and response are detected. Anything that cannot be verified is inconclusive.

#### US-09｜Add verification based on gaps

**Migration tester:** follow-up checks must be chosen from the failures found so far.
Depends on: US-06, US-07, US-08. Evidence: `EV-AGENT-TRACE`.

- AC1: Two inputs with different defects lead to extra cases that depend on the evidence, and not to one fixed replay. The rationale and the tool calls are recorded.
- AC2: Agents cannot change the oracle, the mandatory cases, the budget or the SimPermit.
- AC3: When a limit, an expiry or weak evidence stops the work, the unverified items and the reason for stopping are recorded. Stopping does not count as coverage.

#### US-10｜Drill within approved scope

**Resilience specialist:** drills must be safe and run under conditions fixed in advance.
Depends on: US-01, US-02. Evidence: `EV-DRILL`, `EV-DENY`.

- AC1: A drill starts only within the environment ID, fault types, intensity, limits and expiry of a valid SimPermit. The SimPermit must be issued by a specialist other than the person who requested the run.
- AC2: Production IDs, disallowed tools, expired permits and exceeded limits are rejected before execution and recorded in the audit log. When a permit is issued, environments that are not simulations or belong to another bank, unknown faults and limits outside the policy are also rejected.
- AC3: Cancellation, revocation or expiry stops the injection. The permit is checked again before each injection. Mandatory drills that were not executed are `Incomplete`, not failed. The result of the cleanup is recorded, and an incomplete cleanup blocks further drills.

#### US-11｜Demonstrate effective fallback

**Resilience specialist:** the fallback must be measured while both sides or a shared component fail.
Depends on: US-08, US-10. Evidence: `EV-DRILL`. Related requirements: MR-02, MR-06.

- AC1: The mandatory scenarios for each bank are a failure of a single side, a failure of both sides or a shared component, and insufficient capacity.
- AC2: Failure, switchover, restart, recovery of consistency and draining of the backlog are recorded separately. The counts of processed, rejected and pending items are reconciled.
- AC3: A fallback that starts up in time still fails if consistency or capacity is insufficient.

#### US-12｜Control shared information

**Data owner:** readiness must be shared without leaking details.
Depends on: US-01. Evidence: `EV-EXPORT`. Pseudonymous bank IDs are not anonymization.

- AC1: Information is published only after the output gate has checked the schema, granularity, minimum count and destination.
- AC2: Customer names, accounts, transaction IDs, originals, free text, hashes derived from transactions and disallowed fields are rejected. The reason is logged inside the bank.
- AC3: If suppression or limits on difference queries remove evidence, the central result is inconclusive. It is never zero or a pass.

#### US-13｜Check wave readiness

**PMO:** unmet and unknown conditions must be shown separately, with an explanation of what blocks the wave.
Depends on: US-11, US-12, US-17, US-18. Evidence: `EV-READINESS`. The lifecycle is in [7.1](#71-terms).

- AC1: For each target, the mandatory cases, the drills, the bank's evidence review, and the signature and freshness of the receipt are checked.
- AC2: Any item that is unmet, unperformed, revoked or missing leads to `NotReady` or `Unknown`. The denominator can be reduced only by submitting a new wave.
- AC3: The central view shows permitted metrics only. Authorized bank staff inspect the details.

#### US-14｜Approve a fixed subject

**CAB approver:** an approval must never carry over to changed content.
Depends on: US-13. Evidence: `EV-APPROVAL`. Detailed versions are matched inside the bank, and no confidential content or hashes are sent centrally.

- AC1: The snapshot fixes the participants, kit versions, receipts, rules and wave conditions. The rules include the rollback criteria agreed in advance, with their version and digest. The approver, decision, reason and expiry are recorded. An approval takes effect only when the quorum of distinct CAB members set by the policy is reached (MVP: 2).
- AC2: Self-approval, approval by an agent, a member counted twice, an invalid expiry and a mismatch with the subject version are rejected.
- AC3: A change of the subject, a withdrawn receipt or an expiry revokes the approval. A Hold resets the approvals. Changed rollback criteria need a new snapshot. Concurrent updates conflict. Nobody can approve from a stale screen.

#### US-15｜Monitor anomalies and inconclusive conditions

**Operations:** the monitor must detect lost observations as well as bad metrics.
Depends on: US-12, US-14. Evidence: `EV-MONITOR`. The monitor is independent of periodic CI.

- AC1: Approved thresholds, durations, windows and freshness are evaluated without LLMs. Only the rollback criteria frozen in the approved snapshot are used. If the criteria differ or are missing, the result is `Unknown` and the wave is suspended.
- AC2: Missing, expired and reordered events, suppression and stopped observers are tested. `Unknown` or `Hold` is notified with a reason.
- AC3: Alerts are deduplicated for each rule, subject and window. The version of the evidence and the times of the event and of its detection can be traced.

#### US-16｜Decide from grounded recommendations

**CAB:** the choice between hold, rollback and forward recovery must take reversibility into account.
Depends on: US-15. Evidence: `EV-DECISION`. Related requirement: MR-03.

- AC1: A recommendation lists the rule that was triggered, the window, the evidence, the unknowns and the permitted options. A failure to generate the text never delays the deterministic alerts.
- AC2: After an irreversible point, a simple rollback to the legacy system is not offered. The case is escalated to reconciliation, a stop or forward recovery.
- AC3: The decision and its reason are recorded without any production API. Recording a decision is separate from the actions taken outside the product.

#### US-17｜Assemble traceable evidence

**Bank change manager:** claims must link to evidence without manual editing.
Depends on: US-06, US-11. Evidence: `EV-EVIDENCE`. Closure also refers to US-16. The lifecycle is in [7.1](#71-terms).

- AC1: The manifest lists the execution versions, references to originals, tests, drills, unresolved issues and required decisions.
- AC2: A missing artifact or a broken reference makes the package `Incomplete`. An LLM never invents a replacement.
- AC3: Readiness and closure are sealed separately. An approved readiness package is never rewritten to add closure approvals.

#### US-18｜Independently verify and accept evidence

**Bank auditor:** the auditor must be able to accept or return evidence with reasons.
Depends on: US-17. Evidence: `EV-REVIEW`. Receipts are derived from accepted results. The lifecycle is in [7.1](#71-terms).

- AC1: Signatures, the trusted issuer, artifact digests, mandatory fields and claim references are verified before a person accepts the package.
- AC2: A change made to the content and the manifest together is detected through independent trust, and not by recalculating hashes.
- AC3: A returned package needs a new version that keeps the earlier submissions and decisions. Integrity alone never leads to acceptance.

#### US-19｜Resume safely after interruption

**Platform operator:** a stop must lose no history and duplicate nothing.
Depends on: US-01, US-02. Evidence: `EV-RECOVERY`. The product does not claim end-to-end exactly-once processing. The lifecycle is in [7.1](#71-terms).

- AC1: After a stop before or after a commit or notification, work resumes from durable state and creates no duplicate committed artifacts or approvals.
- AC2: The same idempotency key with changed content is a conflict. The subject version and the permits are validated again on resumption.
- AC3: Cancellation, expiry and unrecoverable errors are terminal. The reason and the last committed state are shown.

#### US-20｜Compare impact and unit costs

**CIO council/PMO:** the work saved must be compared with the added cost at equal quality.
Depends on: US-18, US-19. Evidence: `EV-VALUE`, `EV-COST`.

- AC1: Human work is measured for each stage for the manual, deterministic CI and AI approaches, with identical scope and acceptance criteria.
- AC2: Preparation, review, failure investigation, and evidence and operations work are counted separately from machine runtime.
- AC3: Missing baselines or measurements and sample bias are disclosed. The gaps are never filled with the 70% or USD20 million figures.

#### US-21｜Evaluate model selection

**AI platform owner:** models must be chosen on fixed suitability criteria.
Depends on: US-06, US-09. Evidence: `EV-MODEL`. If there are fewer than two domestic candidates, this is disclosed as a gap and not reported as a comparison.

- AC1: The no-AI approach and two models that comply with the deployment conditions are compared on fixed sets for quality, latency, usage, cost and failures.
- AC2: A high average never offsets a failed mandatory condition for safety or detection. No model is recommended while a gate is unconfirmed.
- AC3: The versions of the model, prompt, tools and datasets are pinned. A model is evaluated again when it becomes unavailable or is retired. The product never switches the model or the country silently.

### 7.6 P1/P2 user stories

| ID/priority | Story | Acceptance/promotion |
| --- | --- | --- |
| US-22/P1 | Separate bank tenants isolate real data | Country fit, identities, network, and storage and recovery are covered, with independent access tests. The logical isolation of the MVP is not sufficient |
| US-23/P1 | The CAB decides from existing ITSM change numbers | There is one approval authority. Progress halts on revocation, sync failure or conflict. Teams only notifies |
| US-24/P1 | SRE checks whether duplication reduces misses | Independent implementations run a fixed replay. Disagreements, shared missing inputs and latency are examined. Duplication is not assurance |
| US-25/P2 | Banks continue approved verification while disconnected | Kits and permits are checked locally, and work stops after expiry. Duplicates and conflicts are handled on reconnection |
| US-26/P2 | A tester adds messages or rail usage rules | Authoritative specifications, expectations and boundaries are reviewed independently. Results for existing profiles do not change |

### 7.7 Main use cases

| ID | Scenario | Normal | Alternative/failure |
| --- | --- | --- | --- |
| UC-01 | Compare the conversions of two banks | Verified kit, generation, independent verdicts, evidence in each bank | A loss at Bank-B fails its readiness. Bank-A is not rolled back |
| UC-02 | Fix and retest | A new kit reviewed by a person, with the regressions that are needed | An agent's attempt to weaken the oracle is denied |
| UC-03 | Drill a common-cause failure | Permitted injection, then recovery, consistency and capacity | A backlog that is not drained is a failure, even if the restart was in time |
| UC-04 | The CAB decides on a simulated wave | Valid readiness for all targets is frozen, and people decide | A version change or a revoked or missing receipt requires a new check and a new approval |
| UC-05 | Handle a breach or a lost observation | Rules are evaluated, and people receive the evidence and options | Alerts persist if the LLM or a notification fails. Inconclusive states are explicit |
| UC-06 | Accept evidence | An independent review of content and integrity inside the bank | Missing or tampered evidence is returned with reasons. The old version is kept |

### 7.8 Nonfunctional requirements

These are `[Proposal]` targets. They are neither measurements nor SLAs. They refer to the following workload, called **B0**.

- 2 banks, with 200 approved cases per bank and 12 known critical mutation types per bank.
- 10 concurrent UI users.
- 100 synthetic monitoring events per second in total.
- After recovery, a load of 100 normal synthetic transactions per second for 60 seconds.

Times with and without model calls are measured separately.

| ID | Subject | MVP target/method | Owner |
| --- | --- | --- | --- |
| NFR-01 | Production operations, unauthorized access, prohibited export | All negative tests are denied. 0 prohibited operations succeed (API, identity and network logs) | Security |
| NFR-02 | Verdicts | All mandatory cases are executed and can be judged. 24 mutations are detected. 0 false rejects | Test |
| NFR-03 | Reproducibility | 3 runs with fixed input, kit and rules agree, except for times and trial IDs | Test |
| NFR-04 | Usability | Read API p95 ≤1 s at B0. Requests are accepted or denied asynchronously, and no HTTP connection is held for an LLM | Dev |
| NFR-05 | Monitoring latency | In a fixed B0 replay, rule to alert p95 ≤5 s and 0 critical misses | SRE |
| NFR-06 | Freshness and missing data | Heartbeat 5 s, freshness 15 s. Unknown ≤5 s after expiry | SRE |
| NFR-07 | Simulated recovery | Restart ≤60 s. Load 100/s. The backlog is drained ≤60 s after input ends. Counts and amounts reconcile. Results are not extrapolated to a real bank | Resilience |
| NFR-08 | Resumption and idempotency | For stops before and after a commit: 0 lost committed states, 0 duplicate artifacts or approvals | Platform |
| NFR-09 | Restore | State and artifacts are restored as a pair. Inconsistent approvals are invalidated. National production RTO/RPO are set separately | Platform |
| NFR-10 | Evidence | 100% of mandatory references are present. Signature and content checks pass. All tampering is detected | Audit |
| NFR-11 | Output boundary | 0 exports of disallowed fields. A sharing failure raises a warning, and local results are kept | Data |
| NFR-12 | Agent limits | Initially 5 extra plans, 30 calls and 200,000 tokens per bank and run (100,000 until 2026-12-31, raised for the token use of the new default model). At a limit, the result is Incomplete with a reason | AI platform |
| NFR-13 | Explanation | Meaning does not depend on color alone. The keyboard can be used. Subject, result and expiry are shown before approval | UX |
| NFR-14 | Observability | Each run has a correlation ID, versions, steps, verdict and usage. Shared logs contain 0 originals, confidential source or prompts | SRE |

Three rules apply when these targets are measured.

- NFR-02 counts expected rejections, and missing cases stay in the denominator.
- NFR-05 records the event time, the collection time and the clock skew.
- p95 values measured under different conditions are not pooled.

## 8. Business Model

The alliance owns the product as a shared platform. There is no external pricing, no advertising and no consumer CAC or LTV.

| Cost/value | Treatment |
| --- | --- |
| Common kit, rules and the central minimum | Shared cost of the alliance |
| Execution, specifications and details in each bank | Allocated by the bank's usage and requirements |
| Reduction of manual work | Effort per stage at equal scope and quality |
| Avoided incidents | Described qualitatively, without invented probabilities or losses |
| Existing assets | Deducted only after contracts and environments are confirmed to be usable |

`[Given]` The USD20 million figure is an assumption of the scenario.[C1] Some baselines in the research were calculated backwards from this amount and from the 70%. Using them again is not independent evidence of ROI.[R2]

- Effort reduction = `1 − supported human working time / same-scope manual working time`.
- Net benefit = `independently measured/estimated savings − incremental TCO`.
- Cost/bank regression = `allocated infrastructure/model/storage/operations/review cost / completed comparable bank regressions`.

Costs include failed runs and retries, and the number of generated tests is never inflated. Construction, operations, human work and machine runtime are reported separately. Break-even is still open (F-03). The Japanese configuration in [Q08][Q08] is historical and is not an estimate for the MVP. Only outsourcing and overtime that can be avoided count as cash savings. Time that is redeployed to other work does not.

## 9. Success Metrics

### 9.1 North Star

**The main metric is human working time per independently accepted bank regression package, at identical mandatory scope and quality.** It counts only while coverage, zero production authority, evidence integrity and denial of leakage are all maintained.

| Metric | Definition/denominator | MVP | Production goal |
| --- | --- | --- | --- |
| Effort reduction | Human work on identical approved task sets | 50% is a hypothesis. If it is missed, report the actual value and the causes | 70% (scenario), tested at a real bank |
| Mandatory coverage | Judgeable mandatory cases / approved mandatory cases | 100% per bank. Exclusions only through an approved rule change | Every participant and profile |
| Critical-defect detection | Detected critical mutations / injected critical mutations | 100% of the 24 B0 mutations. This gives no assurance about unknown defects | Sets updated from runs and incidents |
| Proven fallback | Passed pairs / target pairs of bank and mandatory drill | 100% for two banks | Every bank, validated again in the real environment |
| Monitor quality | True positives, false positives, false negatives, detection time | In a fixed replay, 0 critical misses and precision ≥95% (proposed) | Calibrated on real traffic, approved by the CAB |
| First-time acceptance | Submissions accepted the first time / all first submissions | Independent checklist. Every return is reported | Scenario goal verified by a real audit |
| Customer impact | Cutover incidents that affect real customers | Cannot be measured with synthetic data | 0 incidents visible to customers |
| Unit cost | Total cost per comparable regression or accepted package | Budget, usage, retries, allocation | Real contracts and load |

### 9.2 Effort comparison

The comparison covers three approaches: manual work, deterministic CI, and deterministic CI with added AI. All three use identical acceptance criteria and the same fixed stages:

- understanding
- case creation
- preparation
- failure investigation
- drill preparation
- evidence editing and review

Several task sets are used in alternating order. Staffing, experience and sample sizes are reported, together with rework and expert time. Construction is kept apart from repeated work. Results from small samples are observations only. The [validation plan](./validation.md) describes the procedure.

### 9.3 AI quality

| Target | Method | MVP threshold |
| --- | --- | --- |
| Grounding of the understanding | An answer catalogue made by people, fixed synthetic assets | 0 seeded critical dependencies missed, 100% grounding references, expert review |
| Additional verification | Comparison with no AI, adaptation, duplicates | Valid extra cases for the seeded unverified risks |
| Separation of generation and verdict | Negative tests for oracle changes, access to answers and contamination | 0 prohibited operations or overwritten verdicts |
| Drafts of explanations and evidence | Match with the originals, review of ungrounded and contradictory claims | 0 critical contradictions. Unknown grounding is explicit. Drafts are never accepted automatically |
| Model operations | Latency, usage, cost and failure rates on the same set | Compared only after the hard gates for country, safety and quality |

Grading by an LLM is supplemental. It is never the authority for amounts, leakage, the validity of an approval or the integrity of evidence. The answers are isolated from the generators.

Each candidate is repeated five times on identical fixed sets, and the success, variability and failures are reported. Five repetitions do not guarantee statistical power. The sets for development and for the final evaluation are separate. The no-AI approach gets the same inputs and tools.

## 10. Roadmap & Milestones

The project advances on outcomes and evidence, not on dates.

| Gate | Artifacts | Go | No-Go |
| --- | --- | --- | --- |
| G0 Premises | Country and location, official schemas, synthetic profiles, rules, evaluation sets, owners | Authoritative sources, rights, suitability and mandatory inputs are verified | No execution may claim ISO or domestic compliance |
| G1 Deterministic foundation | Kit, oracle, profiles, synthetic twin, denials | Known invalid and boundary inputs are detected, and verdicts are reproduced | Fix this before adding AI |
| G2 Coherent MVP | Five roles, evidence in the bank, sharing, approval, persistent monitor, resumption | All P0 normal and failure paths work, and prohibited operations are denied | Disclose it as a partial implementation |
| G3 MVP acceptance | B0, models, independent review, demo, limits | Mandatory safety and quality are met, and benefits are measured | Reject unsafe or low-quality results. Reconsider the investment if there is no value |
| G4 Environment pilot | Real specifications, national review, bank environments, contracts, measured baseline | The bank and the alliance accept, with drills and restoration in the real environment | Synthetic results are no substitute |
| G5 Production wave | Completion, frozen subject, real approvals, monitoring and evidence | Conditions for each wave are met, and people decide | Formal postponement, reduced scope or continued old operations |

**The MVP demo must show the following.**

- One kit is applied to two banks and detects the semantic loss at Bank-B.
- Drills and incomplete items block automatic approval.
- People judge the recommendations for missing data and for breaches, without any production execution.
- Tampering is detected, and measured work and cost are compared.

A run that was made earlier is labelled with its run ID, version, capture time and the fact that it is a replay. A recording does not prove live autonomy. Communication failures are disclosed.

## 11. Brainstormed Ideas

| Candidate | Adopt if | Reject if |
| --- | --- | --- |
| Fabric analytics or dual monitoring | Usefulness and latency are measured on anonymized metrics | The operating burden exceeds the value |
| ITSM/Teams | There is one approval authority and one data boundary | Notifications would carry business data or create a second authority |
| Azure Local or in-bank models | Independent operation is required and domestic PaaS cannot provide it | There is no case for requiring it at every bank |
| More messages or business types | Official specifications and independent answers exist | Support would be in name only, without usage rules |
| AI Search | The scale of the assets and a search evaluation show the need | A simple index is sufficient |

## 12. GTM & Launch

**Adoption.** The fictional banks come first. Pilot banks are chosen separately. They supply owners, specifications, rights, a sharing policy, mandatory cases, drills and evidence review. Suppliers, operators and substitutes are recorded in an inventory, and dependence on experts is a managed risk. Training covers failed, inconclusive and revoked results, and the difference between a recommendation and its execution.

**Waves and releases.** Readiness to receive comes first, and sending then starts in small waves. The rules of the rail take precedence.[R1] Message changes and core changes are kept separate, and a combined change needs an extra risk review. Plans take calendars, peak periods, schedules and supplier staffing into account. Rail operators are responsible for continuing or retiring the old rail. A kit moves from candidate to verified to approved. Reverting a kit does not roll back a payment.

**Handover.** Bank operations, the federation, domain rules, AI evaluation and incidents have separate owners. The handover rehearses runbooks, stopping and resuming, restore, revocation, evidence review and limits.

**Publication.** The reusable output is the self-contained [verigate accelerator](../accelerator/README.md) with its [white paper](../accelerator/docs/white-paper.md), which is independent of this system (ADR-I12). The document for readers of this system is the [design guide](./design.md). The limits of evaluation, reuse and review stay disclosed. Publication does not show that a third party has reused the work.

## 13. Mockups

Every screen shows **the state, its grounding and the next decision**. The wave readiness screen is an example. For each participant it shows the status of mandatory cases, drills, review and freshness, and the reason that blocks the wave. It shows only rule IDs, counts and receipt IDs that may be shared. Approval stays disabled while a condition is unmet.

| UI rule | Requirement |
| --- | --- |
| Status | Completed execution is not shown as readiness. Unknown is never green |
| Confirmation | Subject, version, evidence, expiry and authority are shown again. Stale screens are rejected |
| Evidence navigation | Within the authorized scope only |
| Recommendations | Deterministic alerts and LLM text can be told apart. Alerts are shown even without text |
| Returns | Reasons, missing items and resubmitted versions are linked |
| Replay | Live or recorded, capture time and run ID are explicit |

## 14. Tech Notes

### 14.1 Architecture & Tech Stack

#### 14.1.1 Trust boundaries and minimum configuration

Three trust boundaries separate the system, and production payments stay outside all of them.

- **Supply chain (nonconfidential).** GitHub review and CI produce a versioned OCI kit with provenance. Each bank verifies the kit when it consumes it.
- **Domestic bank (Bank-A and Bank-B are independent).** A worker handles understanding, testing, drills and evidence. It works with an independent oracle and a synthetic twin. A persistent monitor runs locally, and the model is an approved domestic one. The bank's SQL database holds state and decisions, and its Blob storage holds detailed evidence. After human review, information leaves for the federation only through the sharing policy and a signature.
- **Federation (approved domestic location).** Authorized metrics and receipts feed a persistent deterministic monitor and a UI for readiness and decisions. The human CAB decides, and the central SQL database records it. Central SQL controls which subject versions apply in the banks.

For production payments, the product provides no execution APIs or credentials. No execution path leads to production.

A1, A2, A3 and A5 use bank details inside the bank. A4 works in the federation and explains observations that may be shared, and its model receives anonymized metrics only. The centre never infers evidence that cannot be shared. The MVP uses one tenant, but it still separates the identities, databases, Blob containers and API scopes of the banks. Separate tenants need US-22.

| Failure domain | Separated | Shared dependency / test |
| --- | --- | --- |
| Bank workers | Identities, queues, databases, storage, budgets | Model quotas. Test the latency and completion of Bank-A while Bank-B is overloaded or down |
| Federation control | Receipts, decisions, notifications | During an outage there are no new approvals. Bank work with a valid permit continues |
| Supply chain | Publishing, verification by the consumer | Reuse of verified kits during an outage is defined. Work stops if revocation cannot be verified |
| Evidence retention | Originals, independent trust | SQL, Blob and keys are restored consistently. A partial restore never reactivates an approval |

Scaling depends on concurrency, backlog, model limits, SQL connections and log volume, not on the number of banks. Results for the two-bank B0 workload and for scaling are reported separately.

#### 14.1.2 Technology selection

| Area | MVP choice | Constraint (ADR) |
| --- | --- | --- |
| Language/API/UI | Python 3.13, uv, FastAPI, Jinja, pydantic, pyright | Changed in 0.3 from .NET 10, whose LTS status was checked for 0.2[P9] (ADR-I01) |
| Agents | Copilot SDK harness with versioned Custom Agents, Skills and company profiles | Replaces Agent Framework (ADR-I10). Chat never decides |
| Host | Container Apps for the API and monitor, finite Jobs | No AKS initially. Opt-in: Foundry hosted agents in the bank for A1, A2 and A5 (ADR-I08), and ACA sandboxes for drills and converters (ADR-I09, preview) |
| Business state | Azure SQL only | No parallel Cosmos DB or ledgers. Approval, idempotency and state are transactional (ADR-I02) |
| Artifacts | Bank Blob storage, versioned signed manifests | A hash does not prove authenticity. HSMs or ledgers depend on retention needs |
| Kits | GitHub review and CI, domestic ACR | No real messages or confidential source in hosted CI. GHE.com is not a prerequisite |
| Orchestration | Explicit state machine, durable committed steps | Durable[P10] fits only long or distributed flows and is not selected. The approval authority is separate |
| Observability | OpenTelemetry, domestic App Insights and Log Analytics | No prompt or response bodies. No central collection of raw bank logs |
| Search/tools | Small bank index, typed APIs | AI Search, MCP and A2A are not goals |

Versions are pinned in `uv.lock`. Stored agent conversations never replace the recovery of state from SQL. A preview feature never becomes an implicit dependency of production.

#### 14.1.3 ISO profile and oracle

`[Proposal]` The legacy format is synthetic JSON. The scope is interbank customer transfers in a single currency, with technical acceptance or rejection. No country-specific message and no MT103 is assumed to be universal. These layers are fixed:

- **Messages:** pacs.008.001.08 and pacs.002.001.10, with their namespaces, authoritative XSDs and digests.
- **DemoProfile v1:** mandatory fields, statuses, rules for characters, length and amount, and rules for correlation and duplicates.
- **Answer catalogue:** approved by people.
- **Converter:** versioned separately from the answers.
- **Results:** split into syntax, usage, semantics, invariants, and differences between old and new.

The [verification assets](./validation.md#12-where-the-verification-assets-come-from) and ADR-I11 describe the implementation.

Version 0.3 pinned the SHA-256 of the official ISO XSDs in [schemaset.json](../kit/schemas/schemaset.json) (`factory kit fetch-schemas`). The schema files themselves are excluded while the right to redistribute them is unconfirmed.[P11] Guides for individual rails can have different access terms.[P12]

<!-- FIXME: F-01 XSD retrieval/hashes complete; specification owner must confirm use/redistribution and actual-rail guide/separate XSD. -->

**Mandatory invariants:**

- Amounts are exact decimals with a fixed currency and units. Floating point is not used.
- Business IDs, links between request and response, and parties are preserved. The correlation ID of a run is not a business ID.
- Lengths, encoding and normalization are explicit, and nothing is truncated silently.
- Invalid input is rejected for the expected reason. Valid XML is not a business pass.
- Technical acceptance in pacs.002 is not settlement. Finality is modelled separately.
- XML external entities and external references are disabled. Size, depth and expansion are limited.

An approximate XSD never supports a claim of ISO conformance. DemoProfile is not a certification for CBPR+ or a domestic rail.

#### 14.1.4 Contracts and data model

| Contract | Contents | Scope |
| --- | --- | --- |
| CountryDeploymentProfile | Country; allowed locations for processing, storage, logs, evaluation and restore; suitability evidence; expiry | Country |
| BankProfile | Differences, mandatory cases, usage and sharing rules, versions | Bank only. Nothing derived from it is sent centrally |
| KitManifest / SchemaSet | Versions of kit, validator and specification; digests; issuer; terms of use | Nonconfidential supply chain |
| Run / StepResult | Bank, input references, attempts, versions, state, verdict, reasons, usage | Bank |
| SimPermit | Subject, fault types, intensity, limits, expiry, approver | Bank. Checked before every execution |
| SharedReadinessReceipt | Opaque participant reference, permitted counts, rates and readiness, control token, expiry, signature | Federation. No hashes of transactions or details |
| SharedMetricWindow | Fixed authorized aggregates, windows, freshness, flags for suppression and missing data, rule version | Separate federation stream |
| WaveSnapshot / Decision | Targets, receipts, common rules, policy version, digest; actor, reason and expiry | Central |
| EvidenceManifest | Originals and digests, grounding of claims, signature, predecessor | Details in the bank. The centre holds shared metrics and decisions |

References to participants come from directories and never from customers, accounts or transactions. A signature attests only to the content of the receipt. The central UI never implies that the details were validated again.

**Allowed metrics.** Classes and windows are fixed, free text is not allowed, and the minimum count and granularity are always checked. The allowed metrics are:

- counts of mandatory cases that were executed, passed, failed or inconclusive
- drill verdicts
- recovery time and fallback capacity
- for simulated waves, adoption counts, aggregate amounts and participants
- counts of unexpected rejections and inquiries
- freshness

**Hold rules in the demo.** Any of the following triggers a hold.

- Unexpected loss, duplicates or inconsistency are found inside the bank.
- The unexpected rejection rate is >1% in three consecutive 10-second windows. The denominator is the number of valid simulated submissions in each window. If it is zero, suppressed or insufficient, the result is Unknown. Rejections that a test expects are excluded.
- Data is missing as defined in NFR-06.

Details that cannot be shared are detected in the bank, and the central readiness or Unknown state stops progression. A triggered rule suspends the applicability of the approval until people reconsider it. A frozen snapshot never changes.

**Relations.** Relations between central and bank data are logical, and there are no joins between them. A bank's LocalReview of an EvidenceManifest authorizes the receipts, and WaveParticipants refer to those receipts. `Run` keeps `executionStatus` and `qualificationStatus` separate.

**Common API and event contracts:**

- The server establishes the authenticated scope. A bank ID in the request body never authorizes access.
- Asynchronous responses return `requestId`, `runId`, `idempotencyKey`, the subject version and the acceptance state.
- The same key with the same content returns the same acceptance. Changed content is a conflict.
- An update needs the state version. Expired versions of an approval or resumption are rejected.
- An error returns a reason and a correlation ID. Bank details are kept apart from text that may be shared.
- An event carries its ID, subject, sequence number, event time, collection time and schema version. Duplicates, delays and unknown versions are handled explicitly.

#### 14.1.5 State, approval and evidence ordering

A run has one execution state.

| State | When it applies | What follows |
| --- | --- | --- |
| `Queued` | The run waits to start | `Running`, after the settings and the permit are validated |
| `Running` | Steps are executed | `Completed`, `WaitingForHuman` or another terminal state |
| `WaitingForHuman` | The run needs the expert review of A1 or a permit | Back to `Running`, only with an approved fixed review, a valid permit and the matching subject version |
| `Completed` | The mandatory records are committed | Terminal |
| `Failed` | Invalid configuration or permit, or an unrecoverable error | Terminal |
| `Expired` | The queue, the wait or the run expired | Terminal, with cleanup if it was running |
| `Cancelled` | The run was cancelled | Terminal, with cleanup if it was running |

`qualificationStatus` (`Unknown / Passed / Failed / Incomplete`) is separate from the execution state. A report of failed tests can complete, and a runtime error leaves the qualification Incomplete. Completed therefore does not mean Passed.

No LLM is polled while a run waits. Deadlines and retry limits are fixed at the start.

The order of approval and evidence follows the [lifecycle](#71-terms).

- The CAB binds its decision to a central snapshot that contains the receipts.
- A bank withdraws its receipt if the content changes.
- The centre checks the signature, the expiry and the latest revocation. If this cannot be verified, the result is Hold.
- Versions inside the bank are checked again before final execution.

#### 14.1.6 Autonomy and execution control

Each agent may choose how to work within its role. Deterministic code fixes the limits, and people handle the escalations.

| Role | Autonomous choice | Deterministic | Escalation |
| --- | --- | --- | --- |
| A1 Understanding | More evidence | Read scope, sources, output schema | Contradiction, weak grounding, unsupported language |
| A2 Testing | Next unverified risk | Oracle, mandatory cases, limits | Rule change, budget or iterations |
| A3 Drills | Permitted combinations | SimPermit, environment, faults, stopping | Out of scope, cleanup failure, insufficient capacity |
| A4 Monitoring | Explanation and organization | Thresholds, durations, freshness, finality | Breach, missing data or a decision is needed |
| A5 Evidence | Order of the explanation | Mandatory fields, content references, seals and checks | Missing grounding, contradiction, acceptance |

Agents use typed tools, allowlists and resource ceilings. They have no shell or network by default, and they must not change inputs or scoring in a way that hides a failure.

The table is a charter that code enforces (`src/factory/governance.py`). An agent cannot be built if it has no entry or has a tool that its entry does not list. Conformance tests classify every route that changes state as human-only, operator or ingest. None of them operates production.

- **Accountability.** Each entry names a human owner and an executive sponsor. The owner is `Bank.<bank>.ResilienceLead` for A3 and the federation PMO for the others. The sponsor is the consortium CIO council. Neither is ever an agent. `/api/governance` lists the entries with the prompt version and the policy state.
- **Runtime policy** (ADR-I07, `FACTORY_RUNTIME_POLICY`, off by default). The policy can only tighten: it can deny, escalate to a named human role, mask or warn. It fails closed. Each step summary contains its version and digest.
- **Registry.** The registry records the host, identity, data boundary and access, risk tier and lifecycle. Only A1, A2 and A5 can run as Foundry hosted agents.[P4] `factory governance export` writes a copy without content, including the retirement status of the models.
- **Hosting never moves decisions.** The worker validates drafts from hosted agents and verifies them again deterministically: the citations of A1, the plans of A2 on the bank's own oracle, and the references and numbers of A5. Only the worker signs. The permit checks for A3 stay in the worker. Drills in a sandbox are cross-checked against the twin, and claims by A3 never override deterministic results.

**These controls are always on:**

- A model that repeatedly makes requests outside the charter is stopped (`ToolDenied`).
- Traces contain digests only, and the number of calls is bounded.
- Lineage and the spans `invoke_agent` and `execute_tool` carry governance attributes, and sensitive content is not recorded.
- Queue messages are deleted only for settled runs.
- Staleness is reported.
- Signing rights are granted for each key separately. By default, however, the portal and the worker share one identity, so both can use both keys. The keys are separated in practice only with a separate worker identity (opt-in).

**These controls are opt-in:** a separate worker identity, an Entra identity for each hosted agent, and Prompt Shields.

#### 14.1.7 Company configuration and a shared execution harness

A company can adapt the agents through versioned files, but it cannot widen what they may do. The [harness guide](./agent-harness.md) covers operation, and ADR-I10 gives the rationale.

**What can be configured.** The files set only role prompts, Skills and knowledge, approved models, subsets of the existing tools, and limits. There is one default and one company profile. Files that are invalid or outside the root are rejected. The files cannot add workflows, roles or executable tools. They also cannot widen the charter or the boundaries of the oracle, the permit and human decisions.

**When it takes effect.** The effective configuration and its digest are frozen when a run is created. A resumed run does not pick up later edits.

**One runner.** A single guarded Copilot SDK runner serves Python, the CLI, workers and hosted agents. Formal runs from an IDE use an authenticated, scope-bound MCP connection with the expected digest. Native chats in an IDE stay drafts.

**Limits and evidence.**

- The limits of NFR-12 also cover A5.
- If usage cannot be confirmed, the budget stays reserved and is never counted as zero.
- A failure or exhausted budget of the AI cannot produce a passing result.
- Provenance contains no content.
- Golden data exists only in the oracle image.

Changes are evaluated again under US-21. Tests with a scripted provider show that the connections work. They do not show model quality, residency or acceptance.

### 14.2 Infrastructure & Cloud

**The country is an adoption parameter that is deliberately left open. The product makes no claim of domestic compliance until it is set.**

Domestic is not the same as sovereign. The CountryDeploymentProfile therefore covers operators, control of privileged access and keys, access by support staff, dependencies and disconnection. Legal duties, constraints from the scenario and bank contracts are kept apart.

| Hard gate | Mandatory |
| --- | --- |
| HG-RES | Storage, inference, evaluation, logs and recovery for payment and customer data are domestic |
| HG-LOCAL | Every bank uses an identical kit in its own controlled domestic environment, with confidential data isolated |
| HG-SHARE | Only authorized anonymized test metrics are shared. Data for approval control is classified and approved separately |
| HG-AUTH | Agents have no credentials or execution path for production payments |
| HG-SOV | The suitability of operations, keys and privileged access is supported by evidence |

A design candidate has not passed a gate, and neither has an unknown. The hard gates are separate from G0–G5, and a score never offsets them. Verify each kind of data and processing:

- **Bank assets and results:** storage, backups, restore targets and the people or services that restore.
- **Models:** legal borders compared with the Azure geography, for each model, SKU and API.
- **Evaluators and external tools.**
- **Logs, support and control data:** classified, without business content.
- **Federation:** anonymized metrics and control data only.
- **CI and development:** synthetic or shareable material only. No confidential source goes to Copilot.

A Global deployment may span geographies, and a Data Zone is not the country.[P2][P3] The storage location of GitHub is not the inference location of Copilot.[P8] If recovery or models are not available within the country, use an alternative in the same country, local infrastructure or a reduced scope. Do not assume region pairs.

`[Proposal]` Each bank gets its own Terraform stamp (`modules/bank_stamp`), deployed with azd. Version 0.3 changed this from Bicep (ADR-I01). Secrets are separate. Private connectivity, egress and the identities, keys and stores of each bank are verified. A management-plane Policy does not control the data plane.

### 14.3 Operational Requirements

| Failure | Expected behavior |
| --- | --- |
| LLM unavailable or rate-limited | Retries are bounded. Partial results and the reason for stopping are kept. The oracle and alerts work independently where possible |
| Worker stop | Work resumes from leases and committed steps. An expired permit is not reused |
| Central or communications outage | Bank work with a valid permit continues. No new wave is approved automatically |
| Missing metrics | Unknown or Hold. An old normal value is not the current state |
| Evidence store failure | Incomplete. No success receipt is issued without the mandatory artifacts |
| Notification failure | The alert is kept. Retries and undelivered notifications are shown |
| Restore | The consistency of state and artifacts is checked. Unverified approvals and receipts are revoked |

A transactional Outbox commits the state and the intent to send together. Receivers remove duplicates by event ID and subject version. If a stop occurs between external completion and the commit, idempotent artifact IDs and the attempt history cover it. Charges for retries are included in the cost.

Metrics cover waits, retries, inconclusive results, cancellation, missing data, revocations, returns, and model usage and cost. They can be correlated without raw prompts or messages in shared traces.

### 14.4 Security & Privacy

The [threat model](./threat-model.md) lists the implementation threats (T1–T19), the status of each control and the tests. At product level, the controls are the requirements with negative tests: US-01, US-02, US-03, US-06, US-07, US-09, US-12, US-14 and US-18, NFR-01 and NFR-14, HG-AUTH, and section [14.1.3](#1413-iso-profile-and-oracle).

**Administrator changes** need a separate privilege, a review and an audit record of the reason, subject and expiry. They never count as business approval.

**Opt-in controls** ([14.1.6](#1416-autonomy-and-execution-control), ADR-I07 to ADR-I09) address four risks.

- Forged output from agents.
- Untrusted converter or drill code. A sandbox that cannot be deleted blocks drills, and an unavailable sandbox makes the result Incomplete.
- Identities with too many privileges.
- Sensitive data that reaches a model. The regex detectors are not a DLP system.

**Privacy.** Suppressing buckets below 10 is not legal or statistical anonymization. Assess the subjects, the knowledge of an attacker, repeated releases and the acceptable risk for each country. Pseudonymous bank IDs are not anonymous. Retention, deletion and legal hold are set for each data type, and details stay in the bank. Check how a model stores conversations and monitors abuse. Never disable these silently or assume that they comply.[P3]

**Not deployed or measured.** Defender for AI, whose plan covers the whole subscription, and an APIM gateway are opt-in (ADR-A03). Neither has been deployed or measured.

**One approval authority.** An administrator can remove or bypass Pipelines checks.[P13] Only one system may therefore be the authority. In the MVP it is central SQL. In the future it could be an ITSM, with Pipelines verifying it.

### 14.5 Cost & FinOps

Only the API and monitoring use persistent capacity. Finite tests and drills run as Jobs. The cost covers SQL, storage, logs, network, CI and review as well as models.

Each run has a token budget and a money budget. If prices are unknown, AI under cost control does not run. The budget is reserved from an estimate of the maximum output and reconciled afterwards. If a timeout leaves the usage unknown, the reservation is kept. When the budget runs out, the run stops as incomplete and does not skip mandatory cases.

Compare Regional PTU only after volume and utilization have been measured. Prices in one country are not an estimate for APAC.

### 14.6 Technical Debt & Quality

Build the system in vertical slices, not as five distributed services. The order is:

1. The deterministic core.
2. One bank run.
3. Understanding and adaptive checks.
4. Drills and recovery.
5. Evidence and readiness.
6. Human decisions and persistent monitoring.
7. Value and handover.

The oracle, worker and control components run separately where their authority differs.

| Test layer | Tests | Completion evidence |
| --- | --- | --- |
| Unit/contracts | XML, semantics, invariants, sharing schemas, states and idempotency | Results with rule IDs |
| Mutation/property | Amounts, loss, duplicates, correlation, boundaries | Detection of known critical defects |
| Integration | Adapters for SQL, Blob, identity and models; pinning | Correlation of each step |
| Failure/safety | Restart, outage, missing data, cancellation and expiry, prohibited operations and tampering | Outcomes of negative and recovery tests |
| Agent evaluation | Risk selection, grounding, stopping, models | Fixed evaluation and tool histories |
| E2E | UC-01–06 and all P0 | Bank review and CAB decisions |
| Value | Effort, unit cost, returns and understanding | Comparisons with their conditions |

- Changes to kits, rules, evaluation sets and profile schemas are reviewed together with their impact. CI uses fixed synthetic tests. Models are evaluated on an approved domestic execution environment. Changes to models, prompts and tools are evaluated and tracked separately from the verdict rules.
- The issuer, workflow and content are verified when a kit is consumed. An attestation alone is not enough.[P6] SLSA L3 is claimed only after it has been verified, and the actual level is disclosed.[P7] Rolling back a kit does not make a payment reversible.

## 15. References

| ID | Source | Used for |
| --- | --- | --- |
| C1 | Scenario brief (fictional regional-bank alliance; not in this repository) | Goals, autonomy, sovereignty, metrics |
| R1 | [Payment-rail cases][R1] | Cases, failures, applicability |
| R2 | [Implementation-approach comparison][R2] | Approaches A–E, MRs, costs, stages |
| R3 | [ADR-001][R3] | C at the centre, with E considered in stages |
| R4 | [ADR-C01][R4] | Kit and oracle as code |
| R5 | [ADR-E07][R5] | Separation of approval authority and notifications |
| P1 | [ECB: T2 postponement][P1] | Testing and readiness as conditions for progress |
| P2 | [Microsoft: Model deployment types][P2] | Global, Data Zone, geography |
| P3 | [Microsoft: Data, privacy, and security][P3] | Inference, state, abuse monitoring |
| P4 | [Microsoft: Hosted agents][P4] | Hosting, identity, network |
| P5 | [Microsoft: Agent Service limits and regions][P5] | Locations and storage. Models are checked separately |
| P6 | [GitHub: Artifact attestations][P6] | Provenance, content, limits |
| P7 | [GitHub: Reusable workflows and SLSA L3][P7] | Build and verification by the consumer |
| P8 | [GitHub: Copilot with data residency][P8] | Separation of code and inference |
| P9 | [Microsoft: .NET support policy][P9] | LTS status of .NET 10 |
| P10 | [Microsoft: Agent Framework Durable Extension][P10] | Persistence, waiting for people |
| P11 | [Official ISO 20022 definitions][P11] | **Not retrieved:** direct access returned 403. Contents, versions and terms are unreviewed. Resolve F-01 before G0 |
| P12 | [Federal Reserve: Format documentation and MyStandards FAQ][P12] | General specifications compared with rail-specific specifications and access |
| P13 | [Microsoft: Pipeline approvals and checks][P13] | Disabling, bypass by administrators, records |

The sources were checked on 2026-10-29. Check the country, features, models and prices again before adoption. On 2026-11-02, P13 was added, and P1–P5, P7 and P8 were checked again. That check did not cover SDK compatibility, availability, prices or contracts.

Not every original source of the cases was retrieved again, and a lesson taken from R1 is not a direct verification. The UI, stories, NFR values, B0, contracts and configuration are proposals. Earlier notes and harness assets that are missing are not cited as implemented.

## Appendix A. MR-01–MR-12 traceability

The MRs are derived from the public cases in R2. Some are functions of the product, and others are operations of people or the alliance.

| ID | Requirement | Story/section | Evidence/treatment |
| --- | --- | --- | --- |
| MR-01 | Complete the tests of each bank before progress | US-05, US-06, US-13, US-14 | EV-ORACLE, EV-READINESS, EV-APPROVAL |
| MR-02 | Rehearse with the actual procedures and staff | US-10, US-11, §12 | Simulated in the MVP. Actual staffing is tested in G4 |
| MR-03 | Define the reversible and final points | US-14, US-15, US-16 | EV-MONITOR, EV-DECISION. Finality depends on country and rail |
| MR-04 | Plan receiving, sending and the calendar | US-13, §12 | Review of the wave. The rules of the rail take precedence |
| MR-05 | Detect loss, keep records and allow inquiries | US-06, US-07 | EV-LOSS. Detailed inquiries stay in the bank |
| MR-06 | Test both-side and common failures, and capacity | US-10, US-11 | EV-DRILL. Recovery time alone is insufficient |
| MR-07 | Include unchanged dependencies | US-03, US-04 | EV-CATALOG, EV-REVIEW |
| MR-08 | Keep evidence of comparison, drills and readiness | US-17, US-18 | EV-EVIDENCE, EV-REVIEW |
| MR-09 | Separate message and core changes | 3.2, §12 | Review of the change. The product does not execute a core refresh |
| MR-10 | Continue or retire the old rail | §12, US-16 | Responsibility of the operator. The product does not guarantee it |
| MR-11 | Track adoption, rejection and inquiries | US-12, US-13, US-15 | EV-EXPORT, EV-MONITOR. Amounts only as authorized aggregates |
| MR-12 | Manage suppliers and personnel | 4.2, §12, Appendix C | Ledger of owners, suppliers and substitutes; handover |

## Appendix C. Decisions, unknowns and limitations

### C.1 Decisions

| Decision | Contents |
| --- | --- |
| DEC-01 | The design is APAC-wide. Japanese regimes, dates and regions are not mandatory |
| DEC-02 | Five roles, two fictional banks and a representative flow. No real payments |
| DEC-03 | The principles of approach C, plus the minimum of Azure execution, monitoring and approval |
| DEC-04 | Bank details and shared metrics are separate. No detailed evidence is held centrally |
| DEC-05 | Zero production authority. Rules for verdicts and monitoring are independent of LLMs |
| DEC-06 | ~~.NET 10 first~~ → since 0.3, Python with uv, and Terraform with azd. One language and few platforms are retained (ADR-I01) |
| DEC-07 | Completion, qualification and human acceptance are separate |
| DEC-08 | Signature, provenance, correctness and audit acceptance are separate |
| DEC-09 | Added controls for lifecycle governance are opt-in and can only tighten. The runtime policy stays inside the charter. The model gateway and Defender for AI are infrastructure options. The defaults are unchanged (ADR-I07, ADR-A03) |

### C.2 Unknowns

| ID | Missing information | Owner/evidence | Blocked stage |
| --- | --- | --- | --- |
| F-01 | Authoritative XSD, version and terms. Version 0.3 retrieved and hash-pinned pacs.008.001.08 and pacs.002.001.10. Terms for use and redistribution and the rail guide are unknown | Specification owner. Authorized sources, terms and a SchemaSet review | G0. An approximation is no substitute for conformance |
| F-02 | Country, models, SDK, and domestic processing, storage and restore. The reference uses Japan East and a hybrid sweep for A2. Since 2026-12-31 its default model may process synthetic data anywhere in the APAC data zone, which does not meet HG-RES; a setting restores in-country models (ADR-I03). Contracts and sovereignty are unreviewed | Platform, data and legal owners. Country matrix, contracts, availability and deployment | Before any cloud execution that claims domestic compliance. The country is intentionally an adoption input |
| F-03 | Baselines for work, budget and cost allocation | PMO and CIO. Matched effort, approved budget and rates | ROI, budgeted execution, pilot |
| F-04 | Retention, anonymization, the actual auditor, SLOs and finality | Audit, data and business owners. Approved rules for retention, sharing, recovery and settlement | Actual data, G4 and G5 |
| F-05 | Actual ITSM, operators, disconnection and publication | Federation. Contracts, handover and permission | US-22–25, publication of reusable guidance |

F-01 to F-05 are not completely resolved in 0.3. F-01 and F-02 are partially resolved within the reference scope. Keep the checks before adoption. Agreement to a revision of this document does not mean that a gate was passed, that a bank or auditor approved, or that operation is permitted.

<!-- FIXME: F-02 adoption owner must fix country/model/storage/evaluation/restore suitability; APAC design alone is not verified compliance. -->
<!-- FIXME: F-03 PMO/sponsor must fix baseline, budget, rates/allocation; do not invent savings or ROI. -->
<!-- FIXME: F-04 banks/alliance must agree actual retention/anonymization/audit/SLO/finality; synthetic MVP insufficient. -->
<!-- FIXME: F-05 owners must settle authority/operators/exceptions/publication; external integrations/publication need separate approval. -->

### C.3 Completion definitions

- **PRD:** goals, stories, acceptance, design, sequence, measurements, MRs, and unknowns with their owners can be traced.
- **MVP:** the evidence for G0–G3 exists and the gaps are disclosed. A finished PRD is not a finished MVP.
- **Production:** actual country and bank specifications and operations pass G4 and G5. Synthetic success alone is not enough.

[R1]: ./research/payment-rail-cases.md
[R2]: ./research/implementation-approach-comparison.md
[R3]: ./adr/ADR-001_minimum-configuration-centered-on-c.md
[R4]: ./adr/ADR-C01_version-kits-rules-and-evaluations.md
[R5]: ./adr/ADR-E07_single-decision-authority.md
[Q08]: ./research/Q08_pricing_cost_inputs.md
[P1]: https://www.ecb.europa.eu/press/pr/date/2022/html/ecb.pr221020~432ea01228.en.html
[P2]: https://learn.microsoft.com/azure/ai-foundry/openai/how-to/deployment-types
[P3]: https://learn.microsoft.com/azure/foundry/responsible-ai/openai/data-privacy
[P4]: https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents
[P5]: https://learn.microsoft.com/azure/foundry/agents/concepts/limits-quotas-regions
[P6]: https://docs.github.com/en/actions/concepts/security/artifact-attestations
[P7]: https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/increase-security-rating
[P8]: https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/github-copilot-with-data-residency
[P9]: https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core
[P10]: https://learn.microsoft.com/agent-framework/hosting/durable-extension
[P11]: https://www.iso20022.org/iso-20022-message-definitions
[P12]: https://www.frbservices.org/resources/financial-services/wires/fedwire-services-frequently-asked-questions/fedwire-service-iso-20022-faq/format-technical-documentation-mystandards-frequently-asked-questions/
[P13]: https://learn.microsoft.com/en-us/azure/devops/pipelines/process/approvals?view=azure-devops
