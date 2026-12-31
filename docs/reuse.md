# Reuse guide: apply this asset to your own migration

English | [日本語](./reuse.ja.md)

This guide is for delivery teams, architects, data engineers and test owners who want to use this asset on another migration. It helps you decide whether the asset fits, which part to take, what to replace and where to start. You do not need to know anything about payments.

The asset was built for one fictional case: banks that replace a shared payment gateway. This guide restates the problem, the requirements and the lessons so that they apply to other migrations. It adds no requirement, decision or measurement. The [PRD](./prd.md), the [ADRs](./adr/README.md) and the [evidence index](./evidence/README.md) stay authoritative, and the [documentation index](./README.md#terminology-and-limitations) holds the shared status and limitations.

## 1. Does it fit your migration?

Use it when most of these statements are true:

- Several participants (companies, sites, tenants or teams) must move to one new system or interface.
- One participant that is not ready can harm the others.
- The right answer differs between participants, because each has its own settings.
- Output can have a valid format and still have lost or changed data.
- Detailed test data cannot be collected in one place.
- Someone has to approve the move and answer for it later.

Choose something simpler when one of these is true:

- A format check and a few contract tests already cover what can go wrong.
- Nobody owns the rules, so nobody can say what correct output is. Settle that first.
- One team owns every change. You can still use the checks, but you do not need signed summaries or a shared approval.
- You need to judge free text or the quality of AI output.

## 2. The problem in general terms

**Readiness is judged by dates and reports, not by evidence that someone else can check.** Five conditions make this dangerous:

| Condition | Why it matters |
| --- | --- |
| Shared failure | Participants use one interface, so one failed switch can affect all of them |
| Fixed date | Someone outside the project sets the deadline, so there is pressure to report "ready" |
| Knowledge held by few people | The rules of the old system are spread across code, settings and memories |
| Different tests | Each participant tests in its own way, so results cannot be compared |
| Untested way back | A fallback procedure exists on paper, but nobody has shown that it works or can carry the load |

A pass count does not solve this. It can mislead for three reasons: the expected value is wrong, a case is missing, or the run did not finish. More tests fix only the second. The [white paper](../accelerator/docs/white-paper.md) shows how to tell them apart.

## 3. Four design requirements

Agree on these before you choose products. The wording is general. The last columns say what was shown for the banking case and what is still open.

| Requirement | Why | What it means in the design | Shown on synthetic data | Still open |
| --- | --- | --- | --- | --- |
| **1. No authority over production** (HG-AUTH, NFR-01) | A test system must not be able to cause the incident that it should prevent | No route, credential or button that acts on production. Identities of agents and applications are refused on human-only actions | [15 of 15 approval cases](./evidence/azure/EV-APPROVAL.20261227.json) behaved as expected, in process | Separate people in each role on Azure |
| **2. AI cannot change a verdict** (US-06, NFR-02, NFR-03) | A model can sound certain and be wrong, and its answer can vary | A separate rule engine judges. Agents never see the expected answers. An unfinished run is never Ready | [24 of 24 planted defects](./evidence/azure/EV-ORACLE.20261227.json) detected, no false rejection, the same verdicts in three runs | Defects that nobody imagined. One author wrote both the defects and the rules |
| **3. Details stay with the participant** (US-12, NFR-11, HG-LOCAL, HG-SHARE) | Data may not leave the organisation or the country | Each participant runs its own copy. Only a signed summary with versions, counts, status and reasons leaves | [7 of 7 forbidden requests](./evidence/azure/EV-ACCESS-CLOUD.20261227.json) refused on Azure, 5 to the other bank and 2 to the shared service | A review of re-identification. Internet access was tested for [one host and port](./evidence/azure/EV-EGRESS.20261227.json) |
| **4. People approve a fixed version** (US-13, US-14) | Someone must answer for the decision, and an approved document can outlive its facts | Two people approve a frozen version of the evidence. Any change needs a new approval | After a fix, the server [refused an unfinished run](./evidence/azure/EV-CLOUD-E2E.20261227.json) on Azure | Approval by two different people on Azure |

One question assigns the work: **must the result be the same every time and stand up to an audit?** If yes, a rule or a person owns it. If no, AI may help. In short, AI explores, rules judge and people decide.

## 4. Choose the layer that you need

The layers can be adopted separately. Start with the smallest one that answers your question.

| Layer | What you get | What you need | What you replace |
| --- | --- | --- | --- |
| **Method** | The four requirements, [six design patterns](./design.md#21-six-patterns-you-can-reuse) and [three checks](../accelerator/docs/white-paper.md#3-change-one-thing-at-a-time-to-see-which-problem-you-have) for a pass count | Recorded output of a version that you trust, and an owner for the rules | Nothing. Apply it with your own tools |
| **[verigate](../accelerator/README.md)** | A rule engine, generated boundary tests, readiness and approval logic, and three example packs | Python 3.13. No cloud and no AI | The rule pack and the step that records your system's output |
| **Azure reference implementation** | One environment for each participant, a portal, signed summaries, approval, monitoring, drills and optional agents, deployed with Terraform and azd | An Azure subscription, the [permissions for deployment](../infra/DEPLOY.md#1-prerequisites-once-per-workstation-and-tenant), and accounts for the human roles | See the list below |

**What verigate judges.** It checks the XML or JSON output of one record or message at a time against rules. It has no pack for data pipelines and does not reconcile whole tables. For a data migration, use it for record-level conversion rules and keep your own tools for row counts, totals and load performance.

**What to replace in the Azure implementation.** It was written for payments, and nobody has moved it to another domain yet. A third bank needs only a profile, but another domain needs changes in these places:

| Replace | Where |
| --- | --- |
| Rules, test cases and expected answers | [payments pack](../accelerator/packs/payments_iso20022/pack.json), [tools/gen_kit.py](../tools/gen_kit.py) |
| The system under test and the simulated systems around it | [src/factory/sut/](../src/factory/sut/gateway.py), [src/factory/iso/](../src/factory/iso/legacy.py), [src/factory/twin/](../src/factory/twin/rail.py) |
| What agents may read and try | [synthetic/legacy-gateway/](../synthetic/legacy-gateway/README.md), [probe catalogue](../kit/probes/catalog.json) |
| Thresholds for readiness, sharing and monitoring | `kit/rules/readiness-policy.json`, `kit/rules/export-policy.json`, `kit/rules/monitor-rules.json` |
| Names such as bank and CAB in roles and screens | [src/factory/auth.py](../src/factory/auth.py), `src/factory/web/templates/` |

Keep the boundaries: the separate judge, the export gate, the rule that missing evidence is `Unknown`, and approval of a frozen version. Without them, the result is a different design, and the evidence here says nothing about it.

## 5. Translate the terms

The documents and the code use banking words. Read them as follows. The two right-hand columns are the other examples in verigate.

| In this repository | In general | Orders: file to API | API version upgrade |
| --- | --- | --- | --- |
| Bank | Participant | Seller | Tenant |
| Payment gateway | Shared interface that is replaced | Order API | Customer API |
| Bank profile | Settings of one participant | Currency decimals, maximum number of lines | Order of given and family name, status table |
| DemoProfile v1 | Rule pack with an owner | [orders_edi](../accelerator/packs/orders_edi/pack.json) | [api_v2](../accelerator/packs/api_v2/pack.json) |
| Lost remittance text | Valid format, wrong content | A postal code loses its leading zero | A long name is cut |
| Receipt | Signed summary | Same | Same |
| Wave | Participants that switch together | Same | Same |
| CAB | The people who approve | Name them before you start | Name them before you start |
| Settlement finality | The point after which you cannot go back | Decide it with the rule owner | Decide it with the rule owner |

Rules on settlement and banking regulation do not transfer. Find the rules of your own domain, and an owner for each.

## 6. First steps

Each step has a condition that tells you when it is done. Stop after any step that answers your question.

1. **See the effect.** From the root of this repository, run the customer API example. It needs no cloud account.

   ```bash
   uv run --frozen verigate demo --domain api
   ```

   *Done when* you can explain why `tenant_jp_correct_build_judged_with_default_settings` shows 8 failures although the system is correct.
2. **Agree on the problem and the pass lines.** Write down what must never happen, the four requirements in your own words, and a number or a yes/no condition for each. *Done when* the people who will approve have accepted them, before any code exists.
3. **Name the owners.** You need an owner for the rules, for data location, for cost, for audit and recovery, and for operations. *Done when* each has a name and not only a role.
4. **Stop one run on purpose.** Follow it through your current process to the approval. *Done when* the approval is refused and the reason is shown.
5. **Write one small pack.** Take one message type and two participants with different settings, and follow the [authoring guide](../accelerator/docs/authoring.md). *Done when* a trusted version passes with each participant's own settings, and every other result is a defect or an open question with an owner.
6. **Decide whether you need the Azure implementation.** You need it when participants must be isolated from each other and still be compared. *Done when* the decisions in the [design guide](./design.md) have been checked against your constraints. Then follow the [deployment guide](../infra/DEPLOY.md) with synthetic data.
7. **Try AI last.** Compare it with random choice and with generated tests, using the same number of tests. *Done when* you can name what it found and they did not.

### 6.1 If you build the full system yourself

The steps above take you to a decision. If you then build your own system, work in this order. Each step has an output to finish before you continue.

| Step | Output |
| --- | --- |
| 1. Define what must never be executed | A boundary without production access, with negative tests |
| 2. Fix the country, the bank, the specifications and the usage rights | Authoritative sources, conditions, roles and a list of unknowns |
| 3. Build the deterministic foundation | Independent verdicts for normal, invalid, boundary and mutated cases |
| 4. Complete one run inside one bank | Versions, state, originals, cancellation and resumption |
| 5. Add AI where it is needed | A comparison without AI, and a history of exploration, replanning and stops |
| 6. Measure drills and fallback capacity | Common causes, recovery, consistency and backlog |
| 7. Connect sharing, approval and monitoring | Refused sharing, signatures, versions, revocation and missing data |
| 8. Review independently and assess the value | Accepted and returned packages, human work, costs and limits |

Start with synthetic data. Success there guarantees nothing about a real environment. The [validation plan](./validation.md) has the metadata, tests and thresholds used in this case.

## 7. How it was built

One person set the problem and the pass lines. GitHub Copilot drafted code, tests, Terraform and text. Checks without AI decided whether a change was acceptable. You can use the same process for your own changes.

| Step | Who | Output |
| --- | --- | --- |
| 1. Define | A person | The problem, the scope, and a [PRD](./prd.md) with acceptance criteria and thresholds |
| 2. Decide | A person, with drafts by AI | [ADRs](./adr/README.md) with the rejected options and what would reopen each decision |
| 3. Build | AI, from the acceptance criteria | Code, tests, Terraform and documents. AI receives only synthetic or non-confidential material ([ADR-C02](./adr/ADR-C02_copilot-limited-to-nonconfidential-assets.md)) |
| 4. Check | CI, without AI | Tests, types, document checks, reproducible test data and security scans ([CONTRIBUTING](../CONTRIBUTING.md#before-opening-a-pull-request)). A failed check goes back to step 3 |
| 5. Run | Automation on Azure | Dated records that keep the failures ([evidence index](./evidence/README.md)) |
| 6. Learn | A person | A changed design, a corrected claim or a new check. The pass line stays |

**What was not delegated:** the scope, the pass lines, the line between AI and rules, and the lack of authority over production.

**The pass line stays when a result misses it.** The first monitor found every problem, but 95% of its alerts took up to 26.7 seconds against a target of 5. The target stayed, and the design changed ([ADR-I06](./adr/ADR-I06_single-deterministic-monitor-batch-evaluation.md)). On Azure SQL it now takes 0.9 seconds, at a quarter of the target load ([record](./evidence/azure/EV-MONITOR-CLOUD.20261227.json)).

Nobody recorded the human effort, so this process is not evidence that AI makes a project faster.

## 8. Lessons you can use

Each lesson comes from something that happened here. Sections 8.1 to 8.4 tell the story in the order in which it happened. They describe the past, not the current system.

| What happened | Lesson | What to do in your project |
| --- | --- | --- |
| A run stopped early, its summary did not say so, and [the approval was accepted](./evidence/azure/EV-CLOUD-E2E-FIRST.20261212.json). Every status rule had passed its own test | A status can be lost between correct components | Test that `Unknown` survives every hand-over, up to the refusal |
| A correct API failed 8 of 12 checks when it was judged with [another participant's settings](../accelerator/docs/verification.md#4-judge-every-participant-with-its-own-settings) | The test can be wrong, not the system | Record the settings in every report. Check them before you change the system |
| HTTP 500 was counted as a refusal, and two model checks were [fixed to True](./adr/ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.md) | Code that counts successes needs its own tests | Give each check an error, a timeout and an empty input, and watch it fail first |
| On the same ten new defects, with up to 60 extra tests, five models found [between 16% and 90%](./validation.md#one-result-for-ai-hides-large-differences-between-models), and random choice 89% (Azure, a view chosen after the run). Where the rule fixed in advance applied, the best model led by 5.7 and 2.4 points, and the rule required 10 | A high score says little until random choice has had the same number of tests, and a result holds for one model | Fix the comparison rule before the run. Compare several models on the same defects and name them in every conclusion. Keep AI removable and out of the pass condition |
| The agent missed three defects almost every time, and the tests derived from the specification missed eight others of the same 22. [Together they would miss none](./validation.md#what-round-4-teaches-and-what-it-does-not), by calculation | An average hides which defects a method cannot see. Different methods can fill each other's gaps | List what each method missed. Run the cheap fixed tests completely, then measure what AI adds |
| A failed extra test was recorded, but [it did not stop the bank automatically](./design.md#331-what-the-numbers-say-about-ais-contribution) | Finding a defect and acting on it are two designs | Before you improve the search, decide what a finding does to the approval, and test it |
| The first end-to-end round passed. [A second approval in the same environment](./evidence/azure/EV-WAVE-REPEAT.20261231-azure.json) showed a wrong suspension | One pass from a clean state says little about what depends on history | Repeat the whole path in the same environment, with a second approval |
| Closed network paths, sign-in consent, SQL dialect and skipped deployment steps [appeared only in the cloud](#82-problems-found-only-in-the-cloud) | Local tests do not cover the platform | Run the whole path on the target platform early, with a small scope |
| The bill was about [twice the estimate](./operations.md#83-what-the-bill-changed), because nobody had estimated the volume of telemetry | Logs are a cost item | Estimate log volume, and compare the first full day with the bill |
| Users saw errors that the application never recorded. Alerts fired and [nobody answered](./operations.md#8-what-has-been-measured) | An alert without an owner is only a record | Read the signal nearest to the user, and name who responds |
| One person wrote the defects, the rules and the answers | A high detection score proves little about unknown defects | Let someone else write part of the rules or the defects |
| The author did not know payments, and could not always judge whether an AI explanation was right (the author's own observation, not a measurement) | When code is quick to produce, understanding becomes the limit | Involve a domain expert from the first rule. Write down what you do not know |

### 8.1 From the plan to the first implementation

The first implementation followed PRD version 0.2. These points changed.

| Topic | Before | After |
| --- | --- | --- |
| Code | None | 52 Python files (about 8,200 lines), 68 tests, about 1,850 lines of Terraform, 5 workflows, 81 resources in Japan East |
| Language and infrastructure | .NET 10 and Bicep (DEC-06) | Python with uv, Terraform with azd (ADR-I01) |
| ISO 20022 schemas | Download failed (403) | Official schemas fixed by SHA-256 and not included in the repository (F-01) |
| Country and model | Not chosen | Japan East. `gpt-6.3-astra` in the APAC data zone for synthetic data; `MODEL_PROCESSING=in-country` selects Regional Standard with `gpt-4.1-mini` (F-02, ADR-I03) |
| Evidence | Planned | Measured JSON records |

### 8.2 Problems found only in the cloud

Local tests did not reveal any of the following.

- **Public access was disabled by policy.** Key Vault and Storage could not be reached from outside. Keys are now created through Azure Resource Manager, trust is resolved at run time, and evidence is collected through Log Analytics (ADR-I05).
- **A subscription feature was missing.** `AllowBringYourOwnPublicIpAddress` was not registered.
- **Easy Auth rejected every client** when `allowedApplications` was an empty list (`allowedApplications: []`).
- **Browser sign-in needed administrator consent.** The command-line end-to-end test used a preauthorized client, which hid the requirement.
- **Network rules blocked the banks from the alliance.** The connection used a public host name. The rule now allows port 443 to the static IP address.
- **Azure SQL accepts a different SQL dialect.** Expressions such as `IS 1` and some string lengths failed. CI now also tests with SQL Server.
- **Deployment steps were skipped or overwritten.** `azd deploy` does not run `prepackage`, and overriding a Job removes its environment variables. Signing now happens in `predeploy`, and Jobs are defined in infrastructure code.

### 8.3 What the measurements changed

- **The oracle also found the author's mistakes**: wrong expected values for bank identifiers (BIC) and date checks that were too lenient.
- **A perfect detection score hid a slow monitor.** The first monitor missed nothing, but its p95 latency was 26.7 seconds. Evaluating events in batches reduced it to 0.5 seconds (ADR-I06).
- **Bank-B passed the mandatory drills but not a harder one.** With 1.5 times the normal traffic, it took 50 seconds to restart and 68 seconds to clear the backlog. The limit is 60 seconds.
- **Weak AI results came mostly from the test setup.** In AI evaluation versions v1 to v3, the metrics, prompts and types of the tool arguments mattered more than model capability. AI and fixed tests found different defects, so running them in sequence became the default. Its rate was 0.75, against 0.25 for fixed tests and 0.40 for the model alone. With gpt-4o the sequence stayed at 0.50.
- **That advantage did not hold.** When the comparison was repeated on 2026-12-12, the rate fell from 0.75 to 0.50. Tests derived from the specification, without AI, flag all four builds that contain hidden defects.
- **With equal numbers of tests, no model beat random choice by the required 10 points.** On unused defects, `gpt-6.3-astra` found 95% against 89% on a workstation, and 52% against 50% inside Azure, where the service refused many requests. `gpt-4.1-mini` found between 5% and 9% in three comparisons, always below random choice. Three other models did not beat it either ([EV-ANALYSIS-AZURE](./evidence/local/EV-ANALYSIS-AZURE.json), ADR-I03).
- **A complete run exposed a gap between correct parts.** On 2026-12-12 an unfinished run was reported as Ready. The summary never included the outcome of the run itself.

### 8.4 What operating it changed

On 2026-12-27 the environment was measured as a service, and not only as a test.

- **The bill was twice the estimate.** Nobody had estimated the volume of telemetry. Routine calls are now left out.
- **The errors that users saw were missing from our telemetry.** They came from the sign-in component in front of the portal. An alert must read the signal nearest to the user.
- **One lost request can stop a wave.** That is the intended result of treating missing data as `Unknown`, and it makes small transport faults expensive.

The figures are in the [operations guide, chapter 8](./operations.md#8-what-has-been-measured).

## 9. What this asset does not show

- **A result with real data or a real organisation.** Everything is synthetic.
- **Saved effort or money.** Nobody has measured the human effort.
- **Reuse by others.** The same author wrote all three packs. No other team has written one.
- **A passed acceptance on Azure.** The full rounds of 2026-12-12 and 2026-12-27 have the overall verdict **fail**, and one account held every role.
- **More than two participants on Azure.** Up to eight were tested locally ([EV-ISOLATION](./evidence/local/EV-ISOLATION.json)).
- **Compliance or certification.** Each organisation has to judge that for itself.

## 10. Send back what you learn

The most useful contribution is a pack written by someone else, including the places where this guide did not help. Open an issue or a pull request with these points, and use synthetic data only:

- the kind of migration and the layer that you used
- what you replaced, and what you could not keep
- a check that found something, or one that wasted time
- effort in hours, if you measured it, with and without the asset

[CONTRIBUTING](../CONTRIBUTING.md) has the rules and the checks.
