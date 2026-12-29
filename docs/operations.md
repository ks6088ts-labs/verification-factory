# Operations guide: service levels, runbooks, releases and data retention

English | [日本語](./operations.ja.md)

This guide is for the people who would run the factory: site reliability engineers (SREs), bank operators and the federation's programme management office (PMO). It says what to watch, who acts, what to do when something breaks, and when a new version may go live.

The factory verifies migrations. It does not carry payments, so nothing here restores a payment service. Stopping and rolling back a *wave* is described in [design guide, chapter 4](./design.md#4-monitoring-and-rollback-design). This guide covers the *factory's own* operation.

**Status.** Items without a label are in the code. Items marked `[proposed]` need an owner's decision. Nobody has staffed an on-call rota, and no bank has agreed to any objective here. [Chapter 8](#8-what-has-been-measured) shows what was measured and what was not.

## 1. Service levels

An objective is only useful if missing it changes what someone does. These four cover what the factory promises its users.

| ID | What the user needs | Indicator | Objective (demo) | Alert |
| --- | --- | --- | --- | --- |
| SLO-1 | Pages and status answer quickly | p95 of `GET /api/…` on the portals | ≤ 1 s over 15 minutes (NFR-04) | `api-slow`, severity 2 |
| SLO-2 | Requests do not fail | Share of HTTP 5xx answers | < 1% over 30 days | `api-errors`, severity 2: five or more in 15 minutes |
| SLO-3 | A silent monitor is noticed | Minutes in which the monitor reported ready | ≥ 99% over 30 days | `monitor-silent`, severity 1: no report for 5 minutes |
| SLO-4 | Unfinished work is noticed | Runs that failed, and agents that stopped early | Every case has an owner within one working day | `work-stopped`, severity 2 |

- **These are demo values.** A production service needs values agreed by the banks and the federation (F-04 in the [PRD](./prd.md#c2-unknowns)).
- **No data is not success.** The workbook shows `no data`, and silence raises an alert.
- **An objective is not an acceptance condition.** Acceptance thresholds are in the [validation plan](./validation.md#5-nonfunctional-thresholds) and do not change with operating results.

**If an objective is missed** `[proposed]`, the SRE stops feature releases to that environment until the cause is known. Fixes and rollbacks continue.

The definitions are in [`infra/monitoring.tf`](../infra/monitoring.tf) and [`infra/workbooks/operations.json`](../infra/workbooks/operations.json).

## 2. Who acts

The roles exist in the design. No real person has been named for any of them.

| Alert or event | First responder | Who decides | Informed |
| --- | --- | --- | --- |
| `cutover-hold` (Hold or Unknown in a wave), severity 1 | Federation SRE | CAB: hold, roll back or fix forward | Bank operators |
| `monitor-silent`, severity 1 | Federation SRE | Federation SRE. The wave stays stopped until the monitor is back | CAB |
| `api-slow`, `api-errors`, severity 2 | Federation SRE, or the bank's platform team for its own portal | The same person | PMO |
| `work-stopped`, severity 2 | Operator of the bank that owns the run | Bank operator: rerun, or run without AI | Bank auditor |
| `security-denied`, severity 2 | Security owner | Security owner | Bank auditor |
| Budget: 80% spent or 100% forecast | PMO | PMO | SRE |

- **Severity 1** `[proposed]`: acknowledge within 15 minutes while a wave is running, otherwise on the next working day.
- **Severity 2** `[proposed]`: acknowledge on the same working day.
- **Today, every alert goes to one email address**, the requester's. Real use needs a rota, a paging tool and a second contact.

An agent never acknowledges, closes or acts on an alert.

## 3. Runbooks

Each runbook starts with the first safe action. All of them keep the evidence: do not delete a failed run or edit its record.

### 3.1 A wave shows Hold or Unknown (`cutover-hold`)

1. Do not resume the wave. It is already suspended.
2. Open the federation's monitoring page. Read the rule, the participant and the time.
3. For Unknown, ask the bank whether its sender is running. For Hold, ask for the reconciliation of counts and amounts.
4. The CAB records one of the offered options with a reason. Rollback is not offered after the irreversible point.
5. Resume only with fresh evidence and, if the basis changed, a new approval.

### 3.2 The monitor is silent (`monitor-silent`)

1. Treat every participant as Unknown. Do not approve or resume a wave.
2. Check the `fed-monitor` Container App. A failing `/readyz` restarts it automatically.
3. If it keeps restarting, check the federation SQL database: the `Errors` log, size and connections.
4. After recovery, confirm that new windows arrive and that open alerts are still listed.

### 3.3 A run failed or stopped early (`work-stopped`)

1. Leave the result as Incomplete. It must not be shared as Ready.
2. Read the stop reason on the run page and act on it.

| Stop reason | Action |
| --- | --- |
| `BudgetExhausted` | Read what was covered. Rerun once. If it stops again, use `baseline` (no AI) and report the gap. Do not raise the budget to get a pass |
| `LlmUnavailable`, `UsageIncomplete` | Check the model endpoint and quota. Use `baseline` until it is back |
| `ToolDenied` | Pass it to the security owner. An agent asked for something outside its catalogue |
| `RetryLimitExceeded` | The worker failed more often than allowed. Check the Job's system log before you start a new run |

`CatalogReviewRequired` is not a failure. The run is waiting for a legacy expert.

### 3.4 The API is slow or failing (`api-slow`, `api-errors`)

1. Compare the start of the problem with the last release. If they match, [roll back](#53-roll-back).
2. Check the replica count and the use of SQL. A portal scales from 1 to 3 replicas. The databases do not scale by themselves.
3. If load is the cause, stop bulk readers first. Verification runs use a queue and can wait.

### 3.5 Data is lost or damaged

1. Stop new runs and decisions in that scope.
2. Restore the database to a point in time **as a new database** ([validation plan, chapter 11](./validation.md#11-collect-evidence-from-an-azure-deployment)). Never overwrite the original.
3. Run the restore check. It compares every artefact digest and revokes receipts that it cannot confirm.
4. Take a new snapshot. Approvals made before the restore are not valid.

### 3.6 A signing key may be exposed, or is due for rotation

1. Stop sharing receipts from that bank and revoke the current one. The wave becomes Unknown.
2. Create a new key version in the bank's Key Vault, and pin its ID with `azd provision`.
3. Keep the old public key for as long as evidence signed with it must be verified.
4. Reissue receipts and take a new snapshot. For the kit release key, sign the kit again and deploy.

Nobody has rehearsed a rotation.

### 3.7 A model is retired or changed

1. Without a model, the AI modes stop and `baseline` continues.
2. Evaluate the candidate for each role with the same acceptance threshold ([validation plan, chapter 6](./validation.md#6-autonomymodel-evaluation)).
3. Do not promote a candidate outside the approved country or with a weaker result.
4. Both approved models retire on 2027-04-14. The platform owner checks for an in-country successor every month `[proposed]`.

### 3.8 The budget alert fires

1. Open the workbook. Check tokens by role, then log volume, then compute.
2. Delete scratch databases left by a drill. Reduce the evaluation schedule before you reduce monitoring.

## 4. What is tested, and where

The levels differ in what each test replaces with a stand-in.

| Level | What is real | What is replaced | Where it runs |
| --- | --- | --- | --- |
| Unit | One rule, one state change or one parser | Everything else | CI, on every pull request |
| Integration | Portal, database, state machine, oracle and signing in one process | Azure services, sign-in, and the model (a scripted provider) | CI. Platform tests also run on SQL Server |
| Deterministic evidence | A whole run without AI: 200 required cases for each bank, drills, recovery, approval, separation of participants | Azure and the model | CI |
| Infrastructure | Terraform validation and plans, image boundary, scans | Azure (mock providers) | CI |
| End to end on Azure | Sign-in, network, SQL, keys, queue, model and the CAB decision | Banks, payment rail and messages (synthetic) | By hand after a deployment. The record is kept even if it fails |
| AI evaluation | The real model, on scenarios with known and generated defects | Banks and messages (synthetic) | A Job inside Azure, on a schedule and before a model change |

- **CI never calls a model or a cloud service.** Its result is repeatable, and says nothing about model quality.
- **Coverage must stay at 80% or more.** Nobody may edit expected answers by hand: CI generates them again and compares.
- **The oracle decides the test result at every level.** No test accepts the model's own statement.

The end-to-end level exists because of a real failure. Each state rule passed its own test, but an unfinished run was still approved ([lessons](./reuse.md#8-lessons-you-can-use)).

## 5. Releases

### 5.1 Conditions for promotion

| From → to | Conditions | Enforced by |
| --- | --- | --- |
| Pull request → `main` | All CI jobs pass, and a person reviews | CI gate. Branch protection is a repository setting |
| `main` → test environment | CI succeeded for exactly this commit, and `release.sh verify` passes | [`deploy.yml`](../.github/workflows/deploy.yml) |
| Test → staging `[proposed]` | The end-to-end, access, evaluation and restore steps all have the verdict `pass` on the same commit, with different people in the human roles | `evidence_run.py finalize`. No staging environment exists |
| Staging → production `[proposed]` | The auditor accepts the evidence, the last rollback drill is less than 30 days old, and the CAB approves | Nothing. No production exists |

`release.sh verify` checks three things: every app is healthy on its newest revision, all apps of a group run the same image, and the API refuses anonymous calls.

There are no blue-green or canary releases. Each app has one active revision, because two monitors with different rules could give two answers about the same wave.

### 5.2 Release

```bash
# The rollback target: image digests that run now
./scripts/azd/release.sh snapshot previous-release.txt
azd deploy
# Exits with 1 if a condition is not met
./scripts/azd/release.sh verify
```

On GitHub, `deploy.yml` does the same. It keeps the snapshot as an artefact and puts the old images back if the verification fails.

### 5.3 Roll back

```bash
./scripts/azd/release.sh rollback previous-release.txt
```

- **It changes images only.** Waves, approvals, evidence and databases stay as they are.
- **It refuses the whole file** if one line has a tag instead of a digest, an unknown app or another registry.
- **Database changes so far only add nullable columns**, so the previous version can still read the data. A change that breaks this rule needs its own rollback plan.
- **It does not undo Terraform.** Revert an infrastructure change in Git, read the plan, and apply it with `azd provision`.
- On GitHub, run [`rollback.yml`](../.github/workflows/rollback.yml) with the ID of the deploy run that you want to undo.

### 5.4 Patches

| What | When | How |
| --- | --- | --- |
| Python packages, Terraform providers, base image, GitHub Actions | Weekly | Dependabot waits at least 7 days after a release. Every update runs the full CI |
| Known vulnerabilities and secrets | On every change and weekly | `pip-audit`, Trivy, gitleaks and CodeQL |
| A vulnerability that is being exploited | At once `[proposed]` | Skip the waiting time, not the CI |
| Container Apps, SQL, Storage, Key Vault | Continuously | Microsoft patches the platform. The base image is our responsibility |

## 6. Data: where it is and how long it stays

The reference environment holds synthetic data only. The periods are what the configuration sets today. They are not a legal retention policy.

| Data | Place | Who can read it | Kept for |
| --- | --- | --- | --- |
| Detailed results, evidence packages, agent traces | The bank's own Blob Storage | That bank's application identity, and its people through the portal | Until deleted. Versions are kept, and deleted items can be recovered for 7 days |
| Run state, reviews, audit log | The bank's own SQL database | The same | Until deleted. Point-in-time restore covers 7 days |
| Signed receipts, snapshots, decisions | Federation SQL database | The federation's identity, and people with a federation role | Until deleted. A receipt is valid for 48 hours and a snapshot for 24 |
| Monitoring counts | Federation SQL database | The same | Until deleted. They contain no names, accounts or message text |
| Logs | Log Analytics, Japan East | Platform operators | 30 days. IDs, versions, verdicts and usage only. Never prompts, model answers or messages |
| Prompts and model answers | The model service processes them. The bank's trace keeps tool calls and reasons | The bank | The model service's own terms apply. Check them before you use real data |
| Evaluation results | Operations storage | Evaluation identity, deployer | Until deleted |

**Before real data is used** `[proposed]`, the data owner decides the retention period for each row, who may delete, whether evidence needs immutable storage, and how to handle a person's request for deletion. None of this has been decided (F-04).

## 7. Availability and disaster recovery

The factory is not in the payment path. If it stops, payments continue and waves wait. The choices follow from that.

| What fails | Today | Decision and reason |
| --- | --- | --- |
| A process | The queue delivers the work again, and the run resumes at the last committed step | **Adopted.** Lost evidence would cost more than waiting |
| A replica | Portals run 1 to 3 replicas. The monitor runs exactly one and is restarted | **One monitor on purpose.** Two could disagree. Silence raises an alert, and a wave with stale data stops |
| An availability zone | Not covered. SQL is not zone-redundant, and storage is locally redundant (LRS) | **Not adopted here.** Before a first real wave, choose zone-redundant SQL and storage (ZRS) |
| The region | Not covered. There is no second region | **Not adopted.** A second region must be in the same country, and its keys, models and operators need approval first (F-02) |
| One bank's stamp | The others continue. The wave becomes Unknown and cannot be approved | **Adopted.** Shown locally only. On Azure the banks still share an environment, a model account and a region |

- **RTO and RPO for production are not set.** The measured restore times describe one small database.
- **Reassess** if a wave cannot wait for a restore of about 10 minutes.

## 8. What has been measured

All results are from one Azure reference environment with synthetic data, 2026-12-25 to 2026-12-27. One account held every role.

| Question | Result | Record |
| --- | --- | --- |
| How many readers can the status API serve? | p95 stays within 1 s up to 20 concurrent readers. It is 1.2 s at 40 and 1.4 s at 80, at about 190 requests a second. 0 errors in 21,136 requests | [EV-LOAD](./evidence/azure/EV-LOAD.20261227.json) |
| How fast does monitoring detect a problem? | p95 917 ms on Azure SQL at 26 windows a second, a quarter of the target load. 8 of 8 injected problems found, 0 false alerts | [EV-MONITOR-CLOUD](./evidence/azure/EV-MONITOR-CLOUD.20261227.json) |
| Do the alerts fire? | Three of the six rules have fired: `cutover-hold`, `work-stopped` and `api-slow`. **Nobody acknowledged one** | [EV-ALERTS](./evidence/azure/EV-ALERTS.20261227.json) |
| How long does a rollback take? | 212 s for 12 apps and jobs, including the checks. Rolling forward again took the same | [EV-RUN-RELEASE-2](./evidence/azure/EV-RUN-RELEASE-2.20261227.json), [EV-RUN-RELEASE-3](./evidence/azure/EV-RUN-RELEASE-3.20261227.json) |
| How long does a database restore take? | 123 s for one small database, 10 artefacts, 0 mismatches. Earlier rounds took 521 s and 614 s | [EV-RESTORE](./evidence/azure/EV-RESTORE.20261227.json) |
| Is outbound traffic blocked? | Yes, for one host and one port. It worked only while a temporary rule allowed it | [EV-EGRESS](./evidence/azure/EV-EGRESS.20261227.json) |
| What does it cost? | USD 19.89 for the full day of 26 December, about twice the list-price estimate | [EV-COST](./evidence/azure/EV-COST.20261227.json) |

### 8.1 One lost request stopped a wave

This happened at night on 25 December (UTC), in a simulated wave. Nobody was watching.

| Time | What happened |
| --- | --- |
| 21:52:28 | The federation portal answered HTTP 500 to one report from the monitor |
| 21:52:34 | The missing data became `Unknown` (`MON-DATA-01`), and the wave stopped |
| 21:53:42 | The alert `cutover-hold` fired |
| 27 December | The load test showed the same HTTP 500, and the cause was found |

- **Cause.** The sign-in component in front of the portal reused a connection that the portal had just closed. The portal never saw the request, so its own telemetry showed no error.
- **What worked.** Missing data was not taken as normal.
- **What did not.** The new alert for HTTP 5xx would have missed it, and nobody looked for two days.
- **Changes.** The portal keeps connections open for longer than the sign-in component does. The alert now also counts errors from that component. The runbook in [chapter 3](#3-runbooks) covers both.

### 8.2 What the load test changed

| Attempt | Result | Change made afterwards |
| --- | --- | --- |
| [First](./evidence/azure/EV-LOAD-FIRST.20261227.json) | 13 HTTP 500 in 20,714 requests | Longer keep-alive in the portal |
| [Second](./evidence/azure/EV-LOAD-SECOND.20261227.json) | No HTTP 500, but 14 timeouts. The first request to a new replica took 14 s | A replica prepares its connections before it accepts traffic |
| [Third](./evidence/azure/EV-LOAD.20261227.json) | 0 errors in 21,136 requests | — |

Each attempt ran once, so small differences between their latencies mean nothing.

### 8.3 What the bill changed

Telemetry was the second largest item, at USD 5.23 a day. Each database and storage call was recorded, and Log Analytics charges by volume. The filter deployed on 27 December keeps failed calls and drops successful routine ones. In the hour before the round, these records took 37.6 MB for 2,925 requests. In the first 27 minutes after 11:00 UTC, with the filter in place, they took 1.1 MB for 8,290 requests. This comes from a query of the workspace, the two periods had different kinds of requests, and **the saving has not yet appeared on a bill**.

### 8.4 What has not been shown

- A person who receives an alert, uses a runbook and closes the case.
- A release or a rollback through GitHub. The drill ran from a workstation.
- Objectives measured over 30 days. The environment is a few days old.
- The target monitoring load, the loss of a zone or region, and a full rebuild from nothing under a clock.
- More than two banks on Azure. With up to eight participants, isolation was tested only locally ([EV-ISOLATION](./evidence/local/EV-ISOLATION.json)).
