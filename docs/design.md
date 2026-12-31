# Design: decisions, patterns and trade-offs

English | [日本語](./design.ja.md)

This guide is for architects, reviewers and risk owners who ask *why this design*, *what it gave up* and *what can be reused* in another migration that several organisations must complete together. For each decision you will find the problem, the choice, what it costs, the alternatives that were rejected, the evidence, the remaining risk and what would change the decision.

The design in brief: details and AI stay inside each bank, rules decide test results, and people decide whether to proceed. In exchange, the design accepts more infrastructure, more states to manage and slower progress. How much AI adds depends on the model. The current one finds more defects than a fixed sweep and than tests derived from the specification, but it has not beaten random choice by the margin set in advance. It is therefore built so that it can be removed.

**Status (2026-12-29; measurements up to 2026-12-27):** this is a proposal, tested on a synthetic [reference implementation](../README.md). It explains decisions already recorded in the [ADRs](./adr/README.md) (architecture decision records) and the [PRD](./prd.md) (product requirements), and it adds no decision, implementation or measurement. If it differs from an ADR or the PRD, they are correct. It does not describe a real-bank implementation, an achieved reduction in incidents or a certified design. The [documentation index](./README.md#terminology-and-limitations) holds the shared status and limitations.

**Labels** follow the [documentation index](./README.md#terminology-and-limitations): `[Given]`, `[External fact]`, `[Proposal]`, `[Measurement]` and `[Unconfirmed]`. Only entries in the [evidence index](./evidence/README.md) count as `[Measurement]`.

**How the guide is organised.** Sections 1 and 2 set the scope and the rules for every decision, and list six patterns that you can reuse. Sections 3–6 explain the decisions. Sections 7 and 8 cover location and cost. Section 9 shows how code enforces the limits. Section 10 says what was confirmed and which observations would prove the approach wrong. The text uses the words of the banking example. To apply it to another migration, start with the [reuse guide](./reuse.md), which [translates the terms](./reuse.md#5-translate-the-terms).

| Term | Meaning |
| --- | --- |
| Payment rail / shared gateway | The national interbank payment system / the alliance's common connection to it |
| ISO 20022, pacs.008 / pacs.002, XSD | Message standard; its transfer and status messages; a format check that cannot detect lost meaning |
| Cutover, wave, CAB | The switch to the new path; a group of banks that switch together; the change board that approves each wave |
| Kit, bank profile, bank stamp | Versioned common test package; settings of one bank; cloud resources of one bank |
| Oracle, mutation | Independent rule checker that alone decides pass or fail; a planted defect that proves the checks work |
| Drill, SimPermit | Simulated rehearsal of failure and recovery; the permit, issued by a person, that limits it |
| Receipt, snapshot | Signed summary that a bank shares with the alliance; the frozen subject that the CAB approves |
| Unknown, Hold | Missing or unverified evidence, which is never a pass; a person's reasoned decision not to proceed yet |

## 1. Positioning and scope

**The example.** A fictional alliance of banks in Asia-Pacific must move its shared gateway to a new national rail and to ISO 20022 messages by a deadline. The experts on the old system are retiring. Dozens of banks test by hand, and nobody has rehearsed the fallback. Data must stay in the country, and only anonymised metrics may be shared. AI never touches production, and a change board approves each wave.

### 1.1 What the system is, and what it is not

`[Proposal]` The system is a **verification and governance platform** for a migration that several organisations carry out together. It orchestrates the work: each bank tests its move to ISO 20022 inside its own boundary, a neutral alliance function checks the signed results, and people decide whether a wave (a group of banks that switch together) may proceed. It does **not** implement a new payment rail, process payments or execute the cutover.

| It is | It is not |
| --- | --- |
| A way for each bank to load its legacy specification and test cases, run a common versioned kit and keep the detailed evidence in the bank | A payment engine, a clearing or settlement system, or a connection to a real rail |
| A deterministic check that a bank's signed receipt is authentic, current and complete, and a readiness value (`Ready`, `NotReady` or `Unknown`) for each bank and wave | An automatic approver. Readiness never approves a wave |
| Deterministic monitoring of shared metrics during a simulated cutover. It records alerts and the options a person may choose | An executor of hold, rollback or forward fix. Every option is a recorded human decision, carried out outside the product |
| AI that reads legacy material and plans extra tests, limited by typed tools and budgets | AI that decides pass or fail, approves, issues permits or raises alerts |

**What crosses from bank to alliance.** A bank shares a signed receipt ([`SharedReadinessReceipt`](../src/factory/contracts.py)). It carries the kit and rule versions, the mandatory test counts, the drill results, the review status, the readiness with its reason codes, a random control token, and the issue and expiry times.

The digests of source code, artifacts and messages stay in the bank's evidence manifest. The export gate rejects values that look like hashes, so the centre cannot infer details from them ([PRD 14.1.4](./prd.md#1414-contracts-and-data-model), [ADR-I05](./adr/ADR-I05_keys-and-trust-under-enforced-private-networking.md)). The receipt also excludes accounts, transaction IDs, original messages and free text. The reference to the participant has no business meaning, and inconclusive tests are counted separately. Classify the identity of the signer separately.

### 1.2 Scope and assumptions

The scope is narrow on purpose. All of it can be built and verified from end to end on synthetic data. Whatever depends on a real rail stays a named decision for an owner, so nobody has to guess.

| Category | Content |
| --- | --- |
| In scope `[Proposal]` | Two fictional banks in one assumed country. Conversion from a synthetic legacy format to pacs.008, and technical acceptance by pacs.002. Five agent roles, deterministic verdicts and drills limited by a permit. Signed receipts, three-valued readiness and human approval of a frozen snapshot. Deterministic monitoring of a simulated cutover, and evidence packages ([PRD 3.1](./prd.md#31-in-scope)) |
| Out of scope | Real funds transfer, clearing or settlement. Real rails, customer data or messages. Replacing core systems. Automated cutover, rollback or fault injection in production. Certification for any jurisdiction or rail. Guarantees of recovery time or data loss (RTO/RPO) for a real bank ([PRD 3.2](./prd.md#32-out-of-scope)) |
| Assumptions `[Given]` | Data stays in the country. Only anonymised metrics are shared. Agents have no authority over production payment flows. A change board (CAB) approves each wave. The rail operator fixes the deadline |
| Deliberately left to owners `[Unconfirmed]` | F-04 in [PRD appendix C](./prd.md#appendix-c-decisions-unknowns-and-limitations): finality and rollback rules for each rail and country, thresholds for business monitoring in production, retention and audit rules, and procedures to reconcile settlement data. F-01: how the official specification may be used. F-02: the sovereignty review |

### 1.3 Separate migrating from deciding that migration may proceed

A migration can fail in more ways than a wrong conversion. Different participants are treated as identical. An incomplete validation is read as complete. A new approval is given on old evidence. A recovery procedure is mistaken for the capacity to recover. The more persuasive AI becomes, the more important it is to detect these confusions.

**Claim:** it matters more to design who decides what, on which evidence, than to give AI broad autonomy.

Moving to the new system and deciding that the move may proceed are two different jobs. Keep them in different hands, and define what may cross the boundary between the participants and the centre for each decision.

| Decision | What may cross the boundary | What would rule out this approach |
| --- | --- | --- |
| Can participants run a common check? | Distribute versioned rules. Bind each participant's local settings to the run | Nobody has agreed the meaning of the rules or owns the exceptions. Resolve the specification first |
| Can the board compare results? | Return a signed readiness receipt and keep the underlying observations local | The board must inspect raw records. This design then needs a separate, authorised review process |
| Can a wave advance? | Freeze the members, the current receipts and the rollback criteria for a human quorum | One party owns every change and ordinary contract tests are enough. Skip the federation |

**Why one success state is not enough.** Formats, rules, counterparties, core systems and procedures change at the same time, but they are separate changes. Converting a message to ISO 20022 does not mean that it follows the rail's usage rules. Technical acceptance does not mean that settlement is final. Never merge "tested", "started" and "approved" into one status.

**Scope.** The proposed system is a **migration and resilience verification factory**. It holds no production credentials and no APIs that execute production actions. When a person approves a production action, the factory still gains no production authority.

### 1.4 What public cases do and do not teach

Public incidents and postponements show which conditions to test. They do not validate this design.

- **The ECB postponed T2 so that users could finish testing.**[1] The lesson is to gate on the completion of participants instead of a date. The case does not validate the AI approach in this guide.
- **The Zengin incident reports**[2] give reasons to test shared tables, settings and dependencies that nobody changed, failures that hit both sides or share a cause, and the throughput of the fallback. Citing them does not prove that this design would have prevented the incidents.
- **The Fedwire policy**[3] shows the Go/No-Go choice before go-live and the recovery choices after it. Switching the route back, reconciling payments in flight, reversing or refunding payments, and recovering forward are different actions.

Turn each case into a test in five steps:

1. Fact: record the source, the passage and its scope.
2. Failure condition: note what is similar to your migration and what is different.
3. Requirement: give it an ID and a responsible role.
4. Test: define the input, the expected result and the original record to keep.
5. Decision: state whether the result means continue, postpone, reduce the scope or redesign.

Never derive savings or avoided losses from these cases.

## 2. How each decision is recorded

Section 3 covers seven decision axes in the same order: **problem**, **choice**, **what it costs**, **rejected alternatives**, **evidence**, **remaining risk** and **what would change it**. The last part comes mainly from the reassessment conditions in the ADRs.

**Premise for all decisions:**

- AI stays off production paths. It only discovers evidence, selects extra tests and drafts explanations.
- Each participant runs the common kit in its own environment, and inside its country where that is required. It keeps the original records.
- Independent rules decide pass or fail. Central systems receive only authorised aggregates and control data.
- People approve a version of the subject that is currently valid. If something is revoked, withdrawn or no longer observed, the decision goes on hold.

One rule applies to every decision ([ADR-001](./adr/ADR-001_minimum-configuration-centered-on-c.md), [ADR-E01](./adr/ADR-E01_role-boundaries-before-products.md)). Fix the boundaries of responsibility first, and choose the fewest parts that demonstrate them. Add a product only for a requirement that is not met, with a measurable improvement, a known additional cost, an owner and a condition for removing it. Also record the pass line, and which failures the new part shares with existing ones.

Each additional platform brings its own cost, owner and failures. Start with the parts that show the boundaries: CI for the kit, domestic containers, an independent oracle, state in SQL, evidence in an in-bank Blob store, monitoring that does not depend on an LLM, and a thin user interface for decisions.

The larger alternatives stay open, under these conditions:

- Compare managed agents bank by bank.
- Edge infrastructure adds GPUs and maintenance.
- Assess low-code tools together with everything they execute externally.
- Two monitors that share the same rules miss the same events. Replay against an independent implementation instead.

### 2.1 Six patterns you can reuse

The decisions contain six patterns that do not depend on payments. The [verigate accelerator](../accelerator/README.md) and its [white paper](../accelerator/docs/white-paper.md) generalise them.

| Pattern | Section | Condition for reusing it |
| --- | --- | --- |
| 1. Separate generation from correctness | 3.3 | Only expectations that experts have agreed become protected rules. Unsettled ones stay unverified. |
| 2. Separate in-bank details from central decision evidence | 3.1 | The parties accept a review inside each bank in place of a central re-evaluation. If central inspection is mandatory, resolve that conflict with the sharing rules first. |
| 3. Bind approval to a valid subject version, not a document | 3.4 | Put the target sets, the rules and the accepted receipts under version control, as well as the documents. |
| 4. Treat Unknown independently | 3.7 | Track the freshness of observations separately from the version of the subject. When a rule fires, suspend the approval and leave the snapshot unchanged. |
| 5. Demonstrate autonomy through behavior, not artifact names | 3.3.2 | The agent can be removed, and its result can be compared with a run without it. Section 10 shows why this matters. |
| 6. Distinguish provenance, integrity, correctness and acceptance | 3.4 | State who can generate, change, sign, verify and accept. A label such as WORM or SLSA is not a guarantee. |

## 3. Decision axes

| Axis | Decision | Main trade-off | ADRs |
| --- | --- | --- | --- |
| Network isolation and data boundaries | The same stamp for every bank, private data planes, and only signed aggregates leave a bank | More resources and private DNS to run. Troubleshooting is harder. The demo in one tenant separates banks logically, not physically | E02, I05, B01, A01 |
| Asynchronous processing | A queue starts finite Jobs, HTTP returns at once, and SQL holds the state with an Outbox | More states to model. Processing is not exactly-once across Blob and SQL | I02, I01 |
| AI vs deterministic processing | Rules or people own the oracle, readiness, monitoring and approval. AI only explores and drafts | Less AI "autonomy" to show. Rules take effort to write and review | I04, I11, A03, I03 |
| Audit and traceability | Records are bound to versions, signed and append-only. One place holds the decisions | Any change needs a new approval. Keys and retention need operating | I05, C01, C03, E07, D03 |
| Failure recovery | Runs resume from committed steps. Checks after a restore invalidate inconsistent approvals | Recovery logic and its tests. RTO/RPO for production is not shown | I02, I06 |
| Uninterrupted operation and staged change | Waves pass evidence gates. Operators keep the legacy path until finality. Bank work continues while the alliance is down | Slower progress. The monitor has a single replica | E06, I06, E05 |
| Missing evidence | Unknown is a state of its own and never becomes a pass | Holds need owners, and safe work may have to wait | E07, I06 |

### 3.1 Network isolation and data boundaries

**Problem.** A bank's source code, messages and evidence must not leave the bank or the country. A central store of these details would break that condition, whatever access controls it had ([ADR-A01](./adr/ADR-A01_reject-centralized-hosted-agents.md)).

**Choice.** Each bank gets the same Terraform stamp (`modules/bank_stamp`) with its own identities, SQL, Blob, Queue and Key Vault, reached through Private Endpoints. NSG egress rules deny the Internet except for Azure service tags. Azure Policy denies Global model deployments. By default, the models may process synthetic data anywhere in the APAC data zone; the in-country setting, which real data would require, denies Data Zone too ([ADR-I03](./adr/ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.md)). The alliance receives only signed receipts and permitted metric windows ([reference implementation](../README.md), [ADR-E02](./adr/ADR-E02_per-bank-boundaries.md), [ADR-I05](./adr/ADR-I05_keys-and-trust-under-enforced-private-networking.md)). It accepts them only from the identities of the bank portals.

**How the evidence flows**

1. The bank receives the kit and verifies its provenance.
2. Agents discover evidence and choose extra tests. The independent oracle judges the tests, and drills run.
3. The originals stay in the bank, where an independent reviewer checks them.
4. An export check confirms the scope, the aggregates and the freshness.
5. The bank sends a signed receipt, the centre freezes a version of the subject, and people decide.

**Who is responsible for what.** Central systems verify the issuer, the authorised content, the control version, the expiry and any withdrawal. They do not verify transactions. In-bank reviewers answer for the validity of the details and deal with the auditors.

![Bank stamp: portal, Queue, worker Job and independent oracle; dedicated SQL, Storage, Key Vault and Private Endpoints; only signed receipts go to federation](./images/02-bank-stamp.drawio.svg)

![Federation verifies receipts through public keys; PMO freezes, CAB approves; monitoring is deterministic and AI only explains](./images/03-federation.drawio.svg)

**What it costs.** Every bank adds resources, private DNS zones and deployment time. Operators lose easy public access for troubleshooting, and key operations moved to the management plane ([ADR-I05](./adr/ADR-I05_keys-and-trust-under-enforced-private-networking.md)).

**Rejected alternatives**

- A central agent platform that holds the details of all banks, for the reason above.
- On-premises infrastructure in every bank by default. It is used only when a requirement proves the need ([ADR-B01](./adr/ADR-B01_in-bank-infrastructure-when-justified.md)).

**Evidence** `[Measurement]`. 9 of 9 sharing constraints held ([EV-EXPORT](./evidence/azure/EV-EXPORT.20261227.json)), and 7 forbidden requests were explicitly denied, 5 to the other bank and 2 to the federation ([EV-ACCESS-CLOUD](./evidence/azure/EV-ACCESS-CLOUD.20261227.json)). Internet access opened only while a temporary rule allowed it ([EV-EGRESS](./evidence/azure/EV-EGRESS.20261227.json)).

**Remaining risk.** The demo separates the banks logically, inside one tenant. Separate tenants are a later user story (US-22 in the PRD). Egress denial is shown for one host and one port. Aggregates may still allow re-identification.

**What would change it.** Additional countries, banks or loads, or a requirement to operate while disconnected, reopen the stamp design (ADR-E02). In-bank infrastructure becomes a candidate if requirements for independent operation grow, suitable cloud services are missing, or a bank can reuse equipment and operators it already has (ADR-B01).

### 3.2 Asynchronous processing

**Problem.** Test runs, drills and model calls take minutes and can fail midway. Inside an HTTP request, they would make the user wait for the model and would lose work on a restart.

**Choice.** A portal accepts a run and returns a request ID immediately. A Storage Queue triggers Container Apps Jobs that KEDA scales. The run is an explicit graph of states in SQL. A transactional Outbox commits each state together with the messages to send. HTTP never waits for an LLM ([ADR-I02](./adr/ADR-I02_sql-persisted-state-graph-and-role-agents.md), [PRD 14.1.5](./prd.md#1415-state-approval-and-evidence-ordering), [PRD 14.3](./prd.md#143-operational-requirements)). Finite Jobs also cost nothing while idle.

**What it costs.** There are more states to design (`Queued`, `Running`, `WaitingForHuman` and the terminal states), and idempotency keys as well. Operators read a state instead of getting an immediate answer. Processing exactly once across Blob and SQL is not guaranteed, so artifact IDs are idempotent and every attempt is recorded.

**Rejected alternatives**

- Synchronous APIs, for the reasons above.
- Durable Functions for every flow. It remains a candidate only for long distributed flows.
- Conversation history as the system of record.

**Evidence** `[Measurement]`. All 12 injected stops resumed (12/12), with 0 duplicate Outbox events ([EV-RECOVERY](./evidence/azure/EV-RECOVERY.json)). The read API had a p95 of 607.98 ms with 0 errors ([EV-API](./evidence/azure/EV-API.json)). Both are historical Azure records.

**Remaining risk.** External calls and model billing are not guaranteed to happen exactly once. The load of dozens of banks has not been measured.

**What would change it.** If approvals wait for several days, leases and polling may become a burden. Durable Extension would then be compared, with one place still holding the approvals (ADR-I02).

### 3.3 AI vs deterministic processing

**Problem.** Verification in finance has to be reproducible and auditable, and a model's answer can vary. At the same time, few people still understand the legacy systems, and fixed tests miss defects specific to one bank.

If the part that generates tests can also change the expected results or the thresholds, it can make itself pass. A second model as the scorer does not solve this, because it can share the first model's biases.

**Choice.** `[Proposal]` One question divides the work: *does the result have to be reproducible and auditable?* If it does, a rule or a person owns it. AI is used where coverage is the bottleneck, in understanding and exploration.

| Work | Who | Why |
| --- | --- | --- |
| Reading legacy code, settings and documents into cited specifications (A1) | AI drafts and a legacy expert confirms | Few people hold the knowledge. Drafts need citations and review |
| Choosing where to look next for defects of meaning (A2) | AI plans within typed tools and budgets | Fixed suites miss defects specific to one bank. The AI only chooses inputs |
| Pass or fail of every test | Independent oracle (separate image and identity) | The result must be reproducible, and nobody may manufacture a pass |
| Checks of test completion, readiness, and receipt signature and expiry | Deterministic code | The same input gives the same answer, which can be explained to an auditor |
| Monitoring rules, alerts and freshness (`Unknown`) | Deterministic monitor | Alerts must not wait for a model or depend on one |
| Approval, permits, acceptance and the response to alerts | People with distinct roles | Accountability cannot be delegated to software |
| Explaining an alert (A4), drafting the evidence narrative (A5) | AI explains the facts it is given | Prose never changes a verdict. Claims that cannot be verified stay Unverified |

**Rules for the verdict.** Base each verdict on approved definitions, usage rules, business invariants and independently prepared answers.

- Record four results separately: the XSD check, the rules, whether the meaning was preserved, and the differences between old and new.
- Use decimal amounts with a fixed currency. Check correlation, duplicates, states that move backwards, and omissions.
- Let AI pick dependencies nobody has explored, or decide how to split failures. It cannot change answer files, scoring, the list of mandatory tests or the limits.

**What it costs.** A probe can expose surprising behaviour, but it cannot supply a missing rule. The owner of the rules must resolve the ambiguity before a new expectation becomes authoritative.

**Rejected alternatives**

- An LLM that judges results (LLM-as-judge).
- AI that approves or raises alerts.
- Schema validation as the whole oracle ([ADR-I11](./adr/ADR-I11_declarative-oracle-and-domain-packs.md)).

**What falls short on its own.** Agreement with the legacy system is only supplementary evidence. A round-trip conversion misses a rule that is wrong in both directions. A human-written oracle can also be wrong, so review it separately for false rejections, known critical mutations and boundary values.

**Evidence.** Two results show the oracle at work. Neither measures what AI contributes.

- [EV-ORACLE](./evidence/azure/EV-ORACLE.json) records 20 failures in Bank-B's 200 mandatory cases (build `gw-b-1.3`, rule `MAP-RMT-01`). A [local test](../tests/test_oracle.py) checks that those 20 cases passed the schema layer, so schema validation alone would have missed them. The number counts cases, not XML outputs.
- A separate exercise with planted mutations detected 24 of 24 and falsely rejected no correct build.

**Remaining risk.** Whether the synthetic rules are valid for a real rail is `[Unconfirmed]`.

**What would change it.** An AI role that adds nothing beyond automated tests is removed (ADR-001). Real usage guides and schemas for a rail would replace the demonstration profile, with an expert review (ADR-I04).

#### 3.3.1 What the numbers say about AI's contribution

No model showed an advantage over random choice, and the effect of AI depends on the model. Five models were compared on new defects with equal numbers of tests. The best, `gpt-6.3-astra`, found 95% on a workstation against 89% for random choice and 37% for tests derived from the specification. That lead is below the 10 points that the rule requires. Inside Azure it was 52% against 50%, with many refused requests ([round 4](./validation.md#round-4-2026-12-31-on-azure)). On the ten defects that all five models could test there, a view chosen after the run, `gpt-6.3-astra` found 90% and `gpt-6.2-sol` 88%, level with random choice (89%). `gpt-6-luna` found 72%, `gpt-5.4-mini` 44% and `gpt-4.1-mini` 16% ([comparison](./validation.md#one-result-for-ai-hides-large-differences-between-models)). Nobody has measured human effort.

| Question | Observed | Limit |
| --- | --- | --- |
| Does AI find hidden defects of meaning that a fixed suite misses? | A fixed sweep plus gpt-4.1-mini found 15/20 opportunities in [November](./evidence/azure/EV-MODEL.json) and **10/20 in [December](./evidence/azure/EV-MODEL.20261212.json)**. It found 10/20 again on [27 December](./evidence/azure/EV-MODEL.20261227.json). The sweep alone found 1/4 each time. On [31 December](./evidence/azure/EV-MODEL.20261231.json), the sweep plus gpt-6.3-astra found **20/20** and gpt-4.1-mini 8/20 `[Measurement]` | 5 repetitions with AI against 1 run without. Unequal numbers of probes. Reused scenarios. Harness and prompts changed between the first two rounds. This is not a ranking |
| Is AI needed to find them? | Not shown. A suite derived from the specification without AI flagged all four builds with hidden defects ([EV-DERIVED](./evidence/local/EV-DERIVED.json)) `[Measurement]` | Local. Its author knew the defects |
| Does the agent choose tests better than chance? | **Not shown.** On 20 unused defects with about 60 further tests, gpt-6.3-astra detected 95%, random choice 89% and derived tests 37% ([EV-HOLDOUT](./evidence/azure/EV-HOLDOUT.20261231.json)). The lead over random choice is 5.7 points (95% interval 0.7 to 10.8, [EV-ANALYSIS](./evidence/local/EV-ANALYSIS.json); p = 0.0013); the rule requires 10. gpt-4.1-mini detected 8% of the same defects, and 5% of [20 others](./evidence/azure/EV-HOLDOUT.20261227.json). Inside Azure, on 40 other defects, gpt-6.3-astra detected 52% and random choice 50%, with 83 of 200 runs stopped by refused requests; on the 22 defects without a refusal, a view chosen after the run, 88% and 82% ([EV-ANALYSIS-AZURE](./evidence/local/EV-ANALYSIS-AZURE.json)) `[Measurement]` | One set of prompts. Silent loss in text and identifiers only. From test 2 to test 33, random choice was ahead. Three runs for each defect; [published guidance](./research/Q09_testing_and_llm_evaluation.md) asks for ten. Derived tests cannot find 11 of the 20 |
| What does an AI run cost? | USD 0.019–0.038 for a whole bank run with gpt-4.1-mini, including drafting (six runs on 2026-12-12, list prices). With gpt-6.3-astra, USD 1.20 for a whole bank run, the mean of 15 runs on Azure on 2026-12-31, and about 1.8 minutes more than without AI | Not an invoice. Excludes review, rework and the platform |
| Does AI help people understand the legacy system? | It depends on the model. In December, recall of edge cases by A1 was 0.067 for gpt-4.1-mini (0.533 in November) and 0.733 for hybrid gpt-4o, against 0.0 without AI. On 31 December it was 0.867 for gpt-6.3-astra on a workstation, and 0.73 and 0.80 on Azure `[Measurement]` | One scenario. An expert must still confirm the drafts |
| Does AI reduce human effort compared with traditional migration work? | **Not measured** | Requires timing manual work (H_M), deterministic CI (H_C) and AI-assisted work (H_A) at the same scope and quality. The value AI adds is `H_C − H_A` ([PRD section 9](./prd.md#9-success-metrics)) |

**Finding a defect and stopping a bank are separate decisions.** The final verdict uses the mandatory tests and the drills. A failed extra test is recorded and shown to the bank's auditor, but it does not change the verdict. Unless the auditor rejects the evidence, a bank can become *Ready* with a defect that the run has found ([test](../tests/test_platform.py)). The benefit is that the verdict does not depend on what an agent happened to try. The cost is that better exploration does not reach the approval by itself. How to close this gap is an open decision. The options, and what else the measurements suggest, are in the [validation plan](./validation.md#what-round-4-teaches-and-what-it-does-not).

#### 3.3.2 Show autonomy and value through behavior

**Problem.** A component called an "agent" may only be a fixed script, and an agent with real freedom may exceed its authority.

**Choice.** Give each role a small, named freedom and a clear point where it hands over to a person. Never delegate pass thresholds, production authority, publication, SimPermits, budgets or approval.

| Role | What it may choose | When a person takes over |
| --- | --- | --- |
| Understanding | Which evidence to inspect next | Contradiction, unsupported language, thin evidence |
| Conversion tests | Which extra risks to test | Rule change, budget or iteration limit reached |
| Drills | Which permitted combinations to run | Out of scope, failed cleanup, low capacity |
| Monitoring | How to explain alerts raised by fixed rules | Breach, missing data, finality |
| Evidence editing | The order of the explanation | Missing data, contradiction, acceptance |

**How to prove autonomy.** Give the agent inputs that fail for different causes. Keep its exploration, its reasons, its tool calls, its replanning and why it stopped. Output that merely varies is neither autonomy nor value.

**How to prove value.** Compare with a run without AI, under identical inputs, tools and acceptance conditions. Compare the extra defects found, duplicates, human corrections, cost, latency and prohibited actions. A good average never makes up for a critical safety failure.

### 3.4 Audit and traceability

**Problem.** An auditor must be able to reconstruct what was approved, on which evidence and by whom, and to prove that nothing changed afterwards.

An approved document can outlive the facts it describes. A receipt may be withdrawn or a rule may change while the document stays "approved". A signature proves who published the content. It does not prove that the content is correct or complete, or that anyone accepted it.

**Choice.** Reviews, packages, receipts, snapshots and decisions are bound to exact versions and digests of the kit, the rules (including the rollback criteria) and the state of the run. Receipts are sealed with a key in the bank's own Key Vault. Signature, provenance, correctness of the content and human acceptance are four separate states. One place, the central SQL database, records every human decision with the person, the reason and the expiry ([PRD 7.5](./prd.md#75-p0-user-stories), [ADR-E07](./adr/ADR-E07_single-decision-authority.md), [ADR-C01](./adr/ADR-C01_version-kits-rules-and-evaluations.md), [ADR-C03](./adr/ADR-C03_verify-kit-provenance-at-consumption.md)).

The requester and the approver are different people. Agent identities, self-approval, decisions made from an outdated screen and conflicting decisions are refused.

**Avoid circular evidence.** The record of a decision cannot be part of the evidence for that same decision. Seal the readiness evidence in the bank, review it and issue receipts, decide against a snapshot of those receipts, and then issue the closure as a new version. Leave the earlier seals untouched.

**Kits.** Build kits from reviewed versions. Let each consumer verify the issuer, the repository, the workflow and the allowed version, in addition to the digest.[5]

**What it costs.** Any change to a version, a receipt or the criteria revokes the approval and needs a new snapshot. Someone must operate the custody, rotation and retention of keys ([ADR-D03](./adr/ADR-D03_document-retention-when-required.md)).

**Rejected alternatives**

- Approval by a chat reply or a notification card ([ADR-D02](./adr/ADR-D02_teams-for-notifications-not-approval.md)).
- Treating a signature as proof that the content is correct.

**What falls short on its own.** A pipeline approval is no substitute for a business approval. Administrators can disable or bypass checks in Azure Pipelines.[6] Keep the real IT service management (ITSM) system as the authority, let pipelines check only that an approval is valid, and audit the exceptions.

Reusing a workflow does not prove an SLSA level. Hashing records again detects nothing if one authority can rewrite both the records and their manifest. Combine independent trust, signatures, retention and history.

**Evidence** `[Measurement]`. 5 of 5 cases of tampering and related problems ([EV-EVIDENCE](./evidence/azure/EV-EVIDENCE.json)) and 10 of 10 approval cases ([EV-APPROVAL](./evidence/azure/EV-APPROVAL.json)) gave the expected result.

**Remaining risk.** No independent auditor has accepted the evidence. Administrators can still change the systems. Such changes are audited, but they are possible.

**What would change it.** The place that holds decisions is reassessed when the requirements for a real ITSM (IT service management) system, its authority model, retention, restoration and exceptions are settled (ADR-E07).

### 3.5 Failure recovery

**Problem.** A restored database must never reactivate an approval whose evidence is gone.

**Choice.** Runs resume from committed steps. After a restore, the state and the artifacts are checked together, and approvals or receipts that no longer match are revoked. While the alliance is down, a bank with a valid permit can continue its work, but no new wave can be approved ([PRD 14.3](./prd.md#143-operational-requirements)).

**What it costs.** Recovery needs its own code paths and tests. Cautious revocation may cause rework.

**Rejected alternative.** A separate workflow engine (Durable Task or Durable Extension) handles long waits well, but it would keep a second authoritative state beside SQL ([ADR-I02](./adr/ADR-I02_sql-persisted-state-graph-and-role-agents.md)).

**Evidence** `[Measurement]`. A point-in-time restore of Azure SQL took 521 s, with 0 mismatches over 5 artifacts ([EV-RESTORE](./evidence/azure/EV-RESTORE.json)). All 12 injected stops resumed (12/12, [EV-RECOVERY](./evidence/azure/EV-RECOVERY.json)).

**Remaining risk.** RTO/RPO for production and failover to another region are unverified. One restore record is not a guarantee.

**What would change it.** The ADRs set no separate condition for restore. The condition for a different workflow engine is the one in section 3.2.

### 3.6 Uninterrupted operation and staged change

**Problem.** A failure on a shared rail stops every member.

**Choice.** The product never sits in the payment path. Payments keep flowing on the path that the rail operator runs. Each step is small and can be reversed until settlement is final:

- Change happens in waves. Each wave is approved on a frozen snapshot and advances through the evidence gates G0–G5 ([ADR-E06](./adr/ADR-E06_evidence-gated-staged-rollout.md)).
- Banks get ready to receive first, and then send in small waves.
- Changes to messages and changes to core systems are kept apart ([PRD 12](./prd.md#12-gtm--launch)).

**What it costs.** Progress is slower, and every postponement becomes a visible decision. The factory's own monitor is one replica, a single point of failure for alerting ([ADR-I06](./adr/ADR-I06_single-deterministic-monitor-batch-evaluation.md)).

**Rejected alternatives**

- Building everything at once instead of adding parts as evidence supports them (ADR-E06).
- Log alerts in Azure Monitor as the source of verdicts. They take minutes and cannot hold the state of a suspended approval, so they are used only for notifications (ADR-I06).

**Evidence.** ADR-E06 records that none of the gates has been passed. Zero-downtime deployment of the factory itself has not been measured.

**Remaining risk.** Continuing and retiring the old rail is the responsibility of its operators. The product does not guarantee it (requirement MR-10 in the PRD).

**What would change it.** The gates are reassessed when assumptions, specifications, responsibilities or measurements change (ADR-E06). If one monitor replica cannot handle more banks, the load is split by participant. If a single point of failure is unacceptable, a duplicated monitor is compared by measurement (ADR-I06, [ADR-E05](./adr/ADR-E05_deterministic-cutover-monitoring.md)).

### 3.7 Missing evidence

**Problem.** A failed test and an inconclusive one are different results, and a missing pass proves neither. If a gap is read as zero or as normal, missing evidence turns into approval.

**Choice.** Never turn suppressed aggregates, stopped feeds, failed revocation queries or unsaved evidence into normal values. Keep four things separate: the state of the execution, the verdict, the human acceptance and the readiness. Apply the first rule that matches:

1. If a version, its freshness or its signature cannot be verified, the result is Unknown and the decision is on hold.
2. If a mandatory condition is unmet, the result is NotReady.
3. Otherwise, people approve, reject or hold.

**What it costs.** Holds need owners. Decide who owns missing data, how it is collected again, whom to contact when someone is absent, which deadlines apply, and how to resubmit with a smaller scope. Never drop a bank from the denominator to reach Ready. A hold stops the decisions in the factory. It does not stop production payments.

**Rejected alternative.** Reading a gap as zero or as normal, for the reason above.

**Evidence** `[Measurement]`. On 2026-12-12 an incomplete run [reached Ready on Azure](./evidence/azure/EV-CLOUD-E2E-FIRST.20261212.json). After the fix, the same situation [was refused](./evidence/azure/EV-CLOUD-E2E.20261227.json). The monitor detected problems within 1 s at p95 on Azure SQL ([EV-MONITOR-CLOUD](./evidence/azure/EV-MONITOR-CLOUD.20261227.json)).

**Remaining risk.** The full target load and how often holds occur have not been measured.

**What would change it.** If missing data or absent staff stall the work in practice, improve collection, escalation and ownership. The rule itself stays.

## 4. Monitoring and rollback design

The product detects a problem, suspends the wave and lists the available responses. People choose, and the banks act. The product never rolls back or resumes a payment system.

### 4.1 System, business and governance monitoring

`[Proposal]` The existing rules in [`kit/rules/monitor-rules.json`](../kit/rules/monitor-rules.json) answer three different questions. The three planes below exist only in this guide, as a reading aid. Neither the rule file nor the code has such a category.

| Plane | What it watches | Existing rules | Severity → product reaction |
| --- | --- | --- | --- |
| **System (telemetry)** | Does observation itself work? Heartbeats, and windows that are missing or cannot be evaluated | `MON-FRESH-01`: no fresh window within 15 s. `MON-DATA-01`: a window is suppressed, missing or has a zero denominator | `Unknown` → wave `Suspended`. It is never treated as normal |
| **Business (transactions)** | Do payments behave as expected? Rejects, loss, duplicates and integrity | `MON-REJ-01`: unexpected reject rate above 1 % in 3 consecutive windows of 10 s. `MON-INT-01`: any unexpected loss, duplicate or integrity anomaly | `Hold` → wave `Suspended` |
| **Governance** | Are the criteria in force the ones the CAB approved? | `MON-CRIT-01`: the rollback criteria differ from the frozen snapshot | `Unknown` → wave `Suspended` until re-approval |

**The factory's own platform** is watched separately. Azure Monitor sends notifications about Hold and Unknown events during a cutover, denied operations, a slow or failing API, stopped work, a silent monitor and the budget ([`infra/monitoring.tf`](../infra/monitoring.tf)). These are only notifications. The deterministic monitor is the source of truth. The [operations guide](./operations.md) has the objectives, owners and runbooks.

**Known gap.** No rule covers technical error rates on the gateway, such as HTTP 5xx or timeouts. Such failures show up only indirectly, as unexpected rejects or missing windows. `[Proposal]` Each bank's existing system monitoring keeps covering technical errors. If the alliance needs them, add an aggregate count as a permitted metric through the export review, with a new rule version that the CAB freezes with the wave. This is not implemented.

### 4.2 Stop, hold, roll back or fix forward

Every alert is saved before any notification or AI explanation. The options are derived from the state ([`options_for`](../src/factory/monitor/engine.py)). The product executes none of them (`executable_by_product: false`). A CAB member records the choice with a reason, and the server refuses an option that is not available.

| Condition | Product does automatically | Options offered to the CAB | Not offered, and why |
| --- | --- | --- | --- |
| System plane `Unknown` (`MON-FRESH-01`, `MON-DATA-01`) | Records the alert and suspends the wave | Hold until data is restored. Contact the participant's operations team | Continue as normal: Unknown is never normal |
| Governance `Unknown` (`MON-CRIT-01`) | Records the alert and suspends the wave | Hold until the CAB approves the criteria in force again | Continue under criteria that were not approved |
| Business `Hold` before the irreversible point | Records the alert and suspends the wave | Hold new submissions. Roll back to the legacy gateway (done by bank operations). Continue with heightened monitoring | — |
| Business `Hold` after the irreversible point | Records the alert, suspends the wave and derives the options of open alerts again | Hold. Reconcile settled payments and fix forward. Escalate to the rail operator | Plain rollback: settled payments cannot simply be reversed |

The irreversible point is simulated: in the reference implementation it is 60 s after the cutover starts. In production it is the point at which settlement becomes final, set by the rail and the country (`[Unconfirmed]`, F-04).

**When to stop and when to roll back `[Proposal]`:**

- Stop (hold) whenever evidence is missing or a rule fires.
- Roll back only if all three conditions hold: the cause is in the new path, the irreversible point has not passed, and a drill has proved the capacity of the legacy path.
- Otherwise, reconcile and fix forward.

The thresholds above are values for demonstration. They are not service-level objectives (SLOs) for production.

### 4.3 Transaction consistency during rollback

`[Proposal]` Payments may be in flight when a wave is held. These principles keep them from being lost or paid twice. The procedure for a specific rail is an owner decision (`[Unconfirmed]`, F-04).

1. **Classify transactions in flight** at the moment of the hold: not yet sent; sent but not acknowledged; technically accepted (pacs.002) but not settled; settled. Technical acceptance is not settlement ([PRD 14.1.3](./prd.md#1413-iso-profile-and-oracle)).
2. **Deduplicate by business ID.** A run ID is not enough. The legacy path must recognise a resubmitted payment by its business ID, so that it is neither duplicated nor lost.
3. **Reconcile counts and amounts** between the two paths before declaring the rollback complete. The drills already require counts and amounts to match after recovery (requirement NFR-07; mandatory drills 6/6 `[Measurement]`, [EV-DRILL](./evidence/azure/EV-DRILL.json)).
4. **Freeze the record of the decision.** Keep the alert, the facts, the chosen option, the person and the reason. Do not modify the snapshot that approved the wave.
5. **Do not roll back settled transactions.** After finality, handle mismatches with the rail operator, by reconciliation and forward correction.
6. **Require new evidence to resume.** A fixed build needs a new run, a new receipt, a new snapshot and a new approval.

**Who clears the hold?** `[Proposal]` The work is divided as follows:

- **Bank operations** isolate the items that were not sent and quarantine every sent item whose outcome is unknown. They query the authoritative record of the rail before considering a resubmission. A timeout does not prove a rejection.
- **The reconciliation owner** matches both paths by business ID, currency, count and amount, and sends unresolved differences to the rail operator.
- **To resume,** a restored heartbeat alone is not enough. The exceptions must be reconciled, the capacity demonstrated and the evidence current. If the basis of the approval changed, the CAB must decide again.

This is a proposal for operations. The product does not implement a recovery path for transactions.

## 5. Generic factory versus domain-specific policy

`[Proposal]` The mechanism for verification and governance does not depend on payments. Data makes it a payment factory. The [verigate accelerator](../accelerator/README.md) shows this split in code: one engine, independent of any domain, runs packs that contain only data. One pack covers payments and two cover unrelated synthetic domains ([ADR-I11](./adr/ADR-I11_declarative-oracle-and-domain-packs.md), [ADR-I12](./adr/ADR-I12_self-contained-accelerator-one-way-dependency.md)). The core has 2,118 lines, and the packs contain 0 lines of Python `[Measurement]` ([EV-PORTABILITY](./evidence/local/EV-PORTABILITY.json)).

| Layer | Generic (reusable) | Payment-specific (replace per domain) |
| --- | --- | --- |
| Verdicts | Layered rule engine, closed expression language, meaning of `Unknown`, adequacy measured with mutations | ISO 20022 schemas, DemoProfile rules, invariants for remittance information and amounts |
| Orchestration | State graph in SQL, Outbox, Jobs started by a queue, budgets, typed tools | Catalogue of probes for conversion risks |
| Governance | Signed receipts, readiness, frozen snapshots, approval by different people, permits | Who sits on the CAB, and which metrics may be shared |
| Monitoring | Deterministic engine, freshness, saved alerts, options derived from whether a step can be reversed | Thresholds, the irreversible point (settlement finality), rollback procedures |
| Agents | Copilot SDK harness, charter of roles, company profiles | Prompts and Skills that know payment messages |

**Other industries `[Illustrative]`.** Moving a telecom billing system, replacing an insurance policy-administration system, or changing the format of public-sector records has the same shape. There are several parties, a legacy format and a deadline. Readiness must be proved without sharing details, and after some point changes cannot be undone. Using the platform there means writing a new pack and choosing the irreversible point. The engine does not change. Reuse by a third party has not been shown.

**Using this outside payments.** The boundary suits any case where several organisations adopt the same rules. When an old API is retired, for example, tenants take the place of banks and response compatibility takes the place of payment rules. Keep the decision boundary, and replace the rule pack, the observation adapter and the recovery policy. The reuse guide lists [what to replace](./reuse.md#4-choose-the-layer-that-you-need). The [API example](../accelerator/docs/verification.md) tests this way of judging. It is not a deployed multi-tenant control plane. Banking rules on finality and regulation do not transfer.

## 6. Agent runtime: simple now, hosted when justified

**Problem.** Agents run in a worker, from a command line and from an IDE. If each place had its own loop, the permissions and budgets could differ.

**Choice.** One Copilot SDK harness, driven by configuration, runs the agents in workers, the CLI and the IDE. The IDE calls the same formal-run service through MCP tools that are bound to one scope, so an IDE and the container application use the same code path ([ADR-I10](./adr/ADR-I10_shared-copilot-sdk-harness.md), [agent harness](./agent-harness.md)). Hosted agents inside a bank for A1, A2 and A5 are opt-in ([ADR-I08](./adr/ADR-I08_in-bank-foundry-hosted-agents.md)). Sandboxes for drills are a conditional extension ([ADR-I09](./adr/ADR-I09_aca-sandboxes-for-drills-and-candidates.md)).

**Why it is enough for now.** The host enforces the boundaries that matter: typed tools, budgets, the separate oracle and the human gates. Where the model runs does not affect them. A more isolated hosted environment separates identities, but it adds no new boundary of authority.

**Where the agent runs does not change what it may decide.** Hosted agents and sandboxes add identity, isolation and egress control. They do not make the output trustworthy. The component that holds the state, the keys and the verdicts therefore treats an agent's result as a typed draft. It validates the IDs, versions, budget and tools, reruns every deterministic check, and replays the chosen tests on its own oracle. A forged result then shows up as a mismatch that can be counted.

**What it costs.** By default, all agents share the identity of the worker. An identity for each agent needs the opt-in.

**Rejected alternatives**

- One central project that hosts all five agents, because bank details would leave the bank (ADR-I08).
- Hosting every role. A3 stays next to the permit check, and A4 runs in the alliance's monitor (ADR-I08).
- An IDE chat that certifies a formal run. The restrictions do not all carry over to it, and a chat is not a verdict (ADR-I10).

**Evidence.** The workers ran on this harness in Azure on 2026-12-12. The IDE entry and hosted agents have run only locally (ADR-I10).

**Remaining risk.** For hosted agents on Azure, the deployment, the invocation, the latency and the cost are unproven. Where they keep session state is Unknown (ADR-I08).

**What would change it.** Hosted agents become the default only after a run on Azure shows all of the following: discovery at least as good, zero mismatches on replay, measured latency and cost, and session state kept in the country.

## 7. Domestic location is only part of operational sovereignty

Running inference in the country does not place everything else there. Evaluators, stateful APIs, logs, backups, restores, tools and support may be elsewhere. Azure deployment types distinguish Global, Data Zone and geography,[4] and a geography is not the same as a legal border. Sovereignty also covers operators, privileged access, keys, suppliers, dependencies and operation while disconnected.

This guide claims compliance with no country's rules. A country profile is a required input. If a check is missing, make the smaller claim:

| Required check | Owner | If missing |
| --- | --- | --- |
| Authoritative specification and usage rights | Business and specification | Run no tests that claim conformance |
| All locations for processing, storage and recovery | Platform, data and legal | Do not write "domestically compliant" |
| Keys, operations, support and exceptions | Platform and operations | Do not write "sovereignty compliant" |
| Granularity of sharing and re-identification risk | Data owner | Share nothing with the centre |
| Acceptance, retention and deletion | Audit and business | Do not write "accepted" |

![Network/domestic-processing guardrails: VNet integration, NSG egress, Private Endpoints, Private DNS and Azure Policy](./images/04-network-security.drawio.svg)

The reference implementation uses Azure Policy, which restricts regions and denies Global deployments, together with private networking. Data Zone deployments are allowed for synthetic data only, so the default configuration does not meet HG-RES for inference; `MODEL_PROCESSING=in-country` denies them. This does not cover operations, keys or support.

Anonymised metrics carry a remaining risk. Pseudonyms and the suppression of small counts can still leak information through the history of what was published. Use fixed aggregations, query limits, a publication history and re-identification tests. When suppression leaves too little evidence, return Unknown.

## 8. Measure economics separately from no-AI improvements

Automation without AI may already deliver most of the benefit, so measure what AI adds on top of it. A baseline calculated backwards from a target, or a cost per test, proves nothing.

Use one unit: a regression package for one bank, accepted independently, with the same scope and quality. Compare work led by people, deterministic automation, and automation with AI added. Include investigation, preparation, correction, failure analysis, drills, evidence editing and review.

```text
Incremental AI net benefit
  = total cost of same-scope deterministic automation
  - total cost with added AI

Total cost
  = initial construction/training
  + period operations/licenses/infrastructure
  + execution/model/storage costs for all attempts
  + human preparation/review/rework
```

- Count review labour once. Count the same inference once, as either capacity or token charges.
- Include failures and retries.
- If no package was accepted, the unit cost is undefined. It is not zero.
- Time saved is not cash saved, and the volume of payments is not a loss. Do not put a monetary value on the impact of an outage that you do not know.

## 9. How the limits are enforced

The limits are enforced by code that runs outside the AI model. This section collects the mechanisms. The reasons and the rejected alternatives are in sections 3 and 6, and the remaining risks are in the [threat model](./threat-model.md).

### 9.1 Which agents and tools can run

Each agent has an entry in a **charter**, which is also the registry of agents ([`governance.py`](../src/factory/governance.py)). The entry lists its tools, its human owner and its sponsor, the CIO council. An agent or a tool that is not listed cannot be built. The registry is available from `GET /api/governance`, and `factory governance export` writes a copy for other inventories.

The autonomy levels come from the scenario. L4 means that the agent completes its own task, L3 that it acts only in simulation, and L2 that it recommends while people decide.

| Agent (PRD 14.1.6) | Level | Limit on that autonomy |
| --- | --- | --- |
| A1 Understanding | L4 | It produces drafts. A legacy expert confirms them |
| A2 Conversion tests | L4 | It chooses tests. The oracle decides the results |
| A3 Drills | L3 | It works only inside a SimPermit |
| A4 Monitoring explanations | L2 | It gives no verdicts. Fixed rules raise the alerts |
| A5 Evidence drafting | L4 | It produces drafts. People accept them |

An optional [runtime policy](../src/factory/policy.py) checks each model and tool call. `FACTORY_RUNTIME_POLICY` turns it on; the default is off. The policy can only tighten the charter (ADR-I07). Hosted agents and sandboxes that deny egress are also opt-in (ADR-I08, ADR-I09).

### 9.2 What only people can do

- **Drills need a permit.** A resilience lead who did not request the run issues the SimPermit. The worker checks it again before every fault injection.
- **A wave needs two different CAB members.** They approve a snapshot that freezes the rollback criteria. The monitor applies only those criteria. If others are in force, it raises `MON-CRIT-01` and suspends the wave.
- **Agent and application identities are refused** on every route reserved for people ([conformance tests](../tests/test_governance.py)).
- **Nobody reviews their own work.** The person who requested a run cannot review its specification or accept its evidence.

The single-user waiver for demonstrations relaxes these separations. It was active in every run on Azure, so those runs do not show them.

### 9.3 How a run waits for the expert

After A1, the run stops in the state `WaitingForHuman` with the reason `CatalogReviewRequired`. A2 cannot start until a person with the role `Bank.<bank>.LegacyExpert` records a review of that exact version, identified by its digest, and an operator resumes the run.

### 9.4 What happens to evidence and receipts

- **The free text that A5 writes is never marked `Verified`.** Its claims stay `Unverified`. If the text claims a pass that the results deny, it is marked `Contradicted` and the auditor sees a warning.
- **An incomplete run cannot be shared as Ready.** Its readiness is Unknown, or NotReady if something mandatory failed.
- **Receipts are checked again.** The bank compares them with the registered evidence and the bank profile. If they no longer match, the receipt is withdrawn. While a withdrawal is still waiting to reach the alliance, the bank cannot share a new Ready.
- **A failed attempt to share returns HTTP 409,** so it cannot be mistaken for success.
- **Corrections create new versions.** Readiness is resubmitted as a new version. Closure evidence is a separate package. It never rewrites the accepted readiness and never issues a readiness receipt.

Resubmission, closure and the contradiction warning have been tested only locally.

### 9.5 How work is saved

The state of a run is a graph stored in SQL. Each step first writes its artifact to Blob storage. It then commits the step and its outgoing events (the Outbox) in one SQL transaction, so both are saved or neither is. A5 follows the same rule: its package ID is deterministic, and it resumes from the saved draft and budget. Blob and SQL do not share a transaction, so the design does not promise exactly-once processing across the two (ADR-I02).

### 9.6 Which rules decide

The `verigate` engine judges the rules in a signed pack, DemoProfile v1. The pack is `kit/rules/demo-profile-v1.json`, copied from `accelerator/packs/payments_iso20022`. The engine reproduced all 7,481 verdicts of the earlier hand-written oracle. A third bank needs only a profile (ADR-I11).

### 9.7 How much an agent may use

One bank run may use at most 5 additional plans, 30 LLM calls and 200,000 tokens (100,000 until 2026-12-31). The budget covers every agent that takes part in the bank run, including A5, and is stored in SQL together with the tool allowlists. Two gaps remain:

- One response can exceed the token limit before further calls stop.
- If a call is stopped before its response arrives, its usage is unknown. Reconciling such calls with the bill has not been done.

The [agent harness guide](./agent-harness.md) explains how the agents, Skills and profiles configure the shared runner, and how a run started from an IDE is tied to one configuration.

### 9.8 Where the boundaries are defined

| Boundary | Defined in | Diagram |
| --- | --- | --- |
| One bank: portal → Queue → worker Job → oracle, with its own SQL, Storage, Key Vault, Private Endpoints and RBAC. Only the bank's own data-plane identity can reach the data | `modules/bank_stamp` | [02](./images/02-bank-stamp.drawio.svg) |
| Alliance: receipt verification, PMO and CAB decisions, fixed-rule monitoring | `federation.tf` | [03](./images/03-federation.drawio.svg) |
| Network: VNet, NSG egress, 11 Private Endpoints and 7 Private DNS zones in the default configuration, Azure Policy | `main.tf`, `ai.tf` and the files above | [04](./images/04-network-security.drawio.svg) |
| Identity: Entra app roles, managed identities, Azure RBAC, GitHub OIDC | `identity.tf` | [05](./images/05-identity-access.drawio.svg) |

No file defines a path to production payments. The [infrastructure guide](../infra/README.md#files-and-corresponding-diagrams) maps every Terraform file to its diagram.

## 10. What was confirmed, and what would refute it

The controls that refuse, detect and hold worked on synthetic data. The benefit of AI did not show clearly.

The implementation covers two fictional banks in Azure Japan East (Python, Terraform, azd, GitHub Actions). It was measured three times: an older version on 2026-11-02, and the current design on 2026-12-12 and 2026-12-27. The values are in the [evidence index](./evidence/README.md), the story of what went wrong is in the [reuse guide](./reuse.md#8-lessons-you-can-use), and identity, monitoring and CI/CD are described in [infra/README.md](../infra/README.md).

![GitHub OIDC deployment to Japan East, two bank stamps/federation inside private networking; no production payment path](./images/01-overview.drawio.svg)

| Pattern | Confirmed | Unconfirmed | Lesson |
| --- | --- | --- | --- |
| 1 Generation and verdict | 24/24 mutations detected, 0 false rejections. The oracle has its own image and identity | Whether the rules are valid for a real rail | Independent answers also caught the author's mistakes |
| 2 Details and centre | In all three rounds, 2 requests were allowed and 7 explicitly denied. A controlled test showed that the network rule blocks the Internet | Hosts and ports beyond the one tested; a review of re-identification | A timeout does not say why. Lift the rule for one address, watch it open, and put the rule back |
| 3 Approval bound to a subject | Tests for self-approval, agents, stale versions and withdrawal. On Azure, a wave that was not ready was held and its approval refused | Approval by different people; concurrent decisions in SQL | Write the autonomy table as tests: charter, inventory of routes, issuer differs from requester, quorum, frozen criteria |
| 4 Unknown | Detection within 1 s at p95 on Azure SQL. **An incomplete run reached Ready on Azure. After the fix, the same situation was refused** | The full target load; how often holds occur | Each status rule can be right while Unknown is lost between them. Test the whole chain |
| 5 Autonomy in behavior | Traces show the agent choosing its next check. A fixed sweep plus gpt-4.1-mini found 15/20, then 10/20 twice; with gpt-6.3-astra it found 20/20. With equal numbers of tests on new defects, that model found 95% and random choice 89%, below the required lead. A comparison on Azure with 40 other defects did not show an advantage either | Other prompts and roles; the effort of correction | Keep the agent removable. Compare it with random choice and with a specification-derived suite, at equal numbers of tests |
| 6 Provenance and acceptance | All combined tampering, re-signing and reuse was detected. A person records acceptance | Acceptance by a real auditor | Add-on controls may only tighten (ADR-I07). APIM and Defender for AI are no substitute |

**Test the parts that count success.** Regression tests found HTTP 500 counted as a denial, uncollected data shown as zero, gates fixed to True and a missed stop at the final commit. Give evaluators timeouts, empty sets, partial data, stops before and after a commit, and times at the edge of expiry. Watch them fail first.

### 10.1 Falsifiable claims

These observations would show that the approach is wrong, and what to do then.

| Hypothesis | Observation that would refute it | Response |
| --- | --- | --- |
| AI improves the additional verification | Under equal conditions it is no better than CI, or it adds review work | Restrict its roles or use no AI |
| Joint decisions work without shared details | The evidence is insufficient for the responsibility the centre carries | Revisit the responsibility model and the acceptance contracts. Never relax the constraints silently |
| The minimum configuration can be operated | State, approvals and monitoring become too complex for the operators | Compare specialised platforms and add one |
| Signatures and reviews make the evidence trustworthy | The issuer, the originals or the versions cannot be verified independently | Redesign the trust anchors and the separation of duties |
| Holds that fail safe work in practice | Missing data or absent staff stall the work | Improve collection, escalation and ownership |

The reference implementation confirms that the controls refuse, detect and hold in a synthetic environment. **It does not confirm that AI reduces human effort.** Usefulness still has to be shown by measurement and by others reusing the approach.

## 11. What this guide does not claim, and before you rely on it

- No decision here has been approved by a bank, a CAB or a regulator. "Design adopted" means a decision inside this proposal.
- The measurements are historical Azure records or local synthetic records, under the conditions in the [evidence index](./evidence/README.md). The current design was measured on Azure on 2026-12-12 and 2026-12-27, each time with one account holding every role.
- Human effort, performance in production, validity for a real rail and compliance with any financial standard have not been shown.
- The planes in section 4.1, the rule for stopping or rolling back and the principles for transaction consistency are proposals. No code enforces them beyond the existing rules and options.

No independent expert has reviewed this guide, and nobody outside the project has reported using it. Treat it as a proposal with synthetic evidence. Before you rely on it in your own project:

- Have experts review the rules of your domain, the point of no return, anonymisation, responsibility for approval, and recovery. In the banking example these are settlement finality and the rail's rules.
- Measure human effort with and without the approach.
- Use only material that you are allowed to use, and no confidential data.

Record where the approach did not transfer, and [send that back](./reuse.md#10-send-back-what-you-learn). Never fabricate feedback, permission or results.

Related: [threat model](./threat-model.md), [validation plan](./validation.md), [operations guide](./operations.md), [ADR index](./adr/README.md).

## References

These sources support the arguments and are not reproduced here. [1] and [4]–[6] were rechecked on 2026-11-02. [2] and [3] rely on earlier checks of the primary sources, and their full text was not retrieved again. For a real rail, check the current authoritative sources.

1. [ECB: Eurosystem reschedules start of renewed wholesale payment system](https://www.ecb.europa.eu/press/pr/date/2022/html/ecb.pr221020~432ea01228.en.html) — a postponement based on user testing and readiness.
2. [Zengin-Net/NTT DATA: Zengin System incident](https://www.zengin-net.jp/announcement/pdf/announcement_20231201.pdf) — lessons on change, validation and fallback.
3. [Federal Reserve: Fedwire ISO 20022 FAQ](https://www.frbservices.org/resources/financial-services/wires/fedwire-services-frequently-asked-questions/fedwire-service-iso-20022-faq/) — policy on migration, participant readiness and recovery.
4. [Microsoft: Deployment types](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/deployment-types) — boundaries of storage and inference for Global, Data Zone and geography.
5. [GitHub: Artifact attestations and reusable workflows for SLSA v1 Build Level 3](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/increase-security-rating) — verification at build time and by consumers.
6. [Microsoft: Pipeline approvals and checks](https://learn.microsoft.com/en-us/azure/devops/pipelines/process/approvals?view=azure-devops) — approvals, disabling checks and administrator bypass.

**Authorship disclosure:** AI helped to organise and draft this guide. The author must verify its recommendations and limits, and is responsible for the evidence of future cases.
