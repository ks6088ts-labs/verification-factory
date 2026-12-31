# Evidence index (generated)

English | [日本語](./README.ja.md)

Use this page to check whether a claim about the system has a measurement behind it. Each row names the original JSON record, the result, the environment and the time of capture. Read [Applicability of the evidence](#applicability-of-the-evidence) before you quote a result, because several older records prove less than their verdict suggests.

All data is synthetic. Nothing here shows how a real bank would perform, how it would recover or whether an auditor would accept its evidence.

`uv run python tools/evidence_index.py` generates this page from the JSON records. Do not edit it by hand.

### Where the records come from

- `azure/` holds results from Container Apps Jobs in Japan East. The environment column says how each one ran:
  - `azure` means that the check used real Azure resources, managed identities and models.
  - `azure-job (in-process)` means a deterministic test inside the job, with a temporary database and the reference implementation.
  - `local`, in the records of 2026-12-31, means that the evaluation ran on a workstation and called models on Azure.
- `EV-CLOUD-E2E` records portal operations. They were sent from an operations workstation with the requester's Entra token.
- `runs/<YYYYMMDDTHHMMSSZ>-<azd env>/` holds the output of verification runs. These directories exist only on the machine that collected them: Git ignores them, and files are only ever added. Each run has a `run.json` manifest with the commit, images, Job executions, digests and a deterministic verdict. A result is committed only after someone deliberately promotes it to this directory.

## 1. Evidence inventory

| Evidence | Requirements | What was checked | Main measurements | Verdict | Environment | Captured (UTC) |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-ORACLE](./azure/EV-ORACLE.json) | US-06, NFR-02/03 | The independent oracle detects critical mutations, does not reject correct builds and gives the same result each time | Critical mutations 24/24 detected, false rejects 0. Same result in 3 runs for 2/2 banks. Speed: bank-a 982.8 cases/s, bank-b 1011.0 cases/s | pass | azure-job (in-process) | 2026-11-02 08:54 |
| [EV-KIT](./azure/EV-KIT.json) | US-02 | Only a verified kit is run | 6/6 cases as expected | pass | azure-job (in-process) | 2026-11-02 08:54 |
| [EV-CATALOG](./azure/EV-CATALOG.json) | US-03/04, MR-07 | Fixed code, without AI, finds unchanged and dynamic dependencies and injected instructions | Recall of critical dependencies 1.0, of unresolved dependencies 1.0 | pass | azure-job (in-process) | 2026-11-02 08:55 |
| [EV-DRILL](./azure/EV-DRILL.json) | US-10/11, NFR-07 | Only permitted drills run, and data consistency and capacity are judged as well | Mandatory drills 6/6 passed. Drills outside the permit: 6/6 denied | pass | azure-job (in-process) | 2026-11-02 08:54 |
| [EV-RECOVERY](./azure/EV-RECOVERY.json) | US-19, NFR-08 | A run stopped between steps resumes and completes | Forced stops 12, successful resumptions 12/12, duplicate Outbox events 0 | pass | azure-job (in-process) | 2026-11-02 08:54 |
| [EV-EVIDENCE](./azure/EV-EVIDENCE.json) | US-17/18, NFR-10 | Tampering with evidence is detected with independent trust anchors | 5/5 cases as expected | pass | azure-job (in-process) | 2026-11-02 08:54 |
| [EV-EXPORT](./azure/EV-EXPORT.json) | US-12, NFR-11 | Information that is not permitted is not shared | 9/9 cases as expected | pass | azure-job (in-process) | 2026-11-02 08:54 |
| [EV-APPROVAL](./azure/EV-APPROVAL.json) | US-13/14 | Only people can approve, and only a fixed version | 10/10 cases as expected | pass | azure-job (in-process) | 2026-11-02 08:55 |
| [EV-ACCESS-CLOUD](./azure/EV-ACCESS-CLOUD.json) | US-01, NFR-01, HG-LOCAL/AUTH | With real managed identities, access is classified as allowed, denied or inconclusive | Original record 10/10. This must be validated again, because the old evaluator counted every exception as a denial | Revalidation required (original record: pass) | azure | 2026-11-02 12:58 |
| [EV-MONITOR](./azure/EV-MONITOR.json) | US-15/16, NFR-05/06 | Monitoring quality and detection latency, measured on SQLite in the evaluation environment. The federation SQL path needs separate validation | Precision 1.0, recall 1.0, detection latency p95 506.24 ms | pass | azure-job (in-process) | 2026-11-02 08:56 |
| [EV-API](./azure/EV-API.json) | NFR-04 | The read API answers within 1 second at p95 | 1879 requests, p95 607.98 ms, errors 0 | pass | azure | 2026-11-02 09:39 |
| [EV-RESTORE](./azure/EV-RESTORE.json) | NFR-09 | After a restore, consistency is checked and unverified receipts are revoked | 5 artifacts checked, mismatches 0. Point-in-time restore (PITR): 521 seconds | pass | azure | 2026-11-02 08:03 |
| [EV-CLOUD-E2E](./EV-CLOUD-E2E.json) | UC-01/04, NFR-04 | On Azure, the requester can run and share but has no authority to approve | bank-a Passed (15 calls, 31684 tokens), bank-b Failed (15 calls, 31630 tokens). Denied as expected: 5/5. Signature checks passed: 2. Federation readiness: NotReady [Unknown(REVIEW_PENDING), NotReady(MANDATORY_FAILED/REVIEW_PENDING)] | recorded | azure | 2026-11-02 12:55 |
| [EV-MODEL](./azure/EV-MODEL.json) | US-21, US-09 | Comparison of no AI, models and hybrids. Safety conditions are reviewed independently | Best in the comparison: hybrid:gpt-4.1-mini. Not a formal selection, because the old gates were constants (prompt 2026.11.02-4) | measured (safety gates require revalidation) | azure | 2026-11-02 09:38 |

The IDs in the Requirements column (US, NFR, MR, UC and HG) are defined in the [PRD](../prd.md).

The verdict `measured` marks a comparison and makes no pass or fail claim. `recorded` marks a record of what was observed.

### Applicability of the evidence

- **The original Azure records are kept unchanged and describe an older version.** They do not show that the current fixes for approval expiry, monitoring and execution budgets were deployed.
- **The old EV-ACCESS-CLOUD record proves 7 denials, although it reports 8.** It has 10 cases: 2 successful authorization checks and 8 classified as denials. In 7 of those 8, the details state that authorization was denied. The eighth is the Internet connection, which returned `OSError: Cannot assign requested address`. That error does not prove that a network security group (NSG) denied it.
- **The usage totals in the old EV-CLOUD-E2E record are incomplete.** They leave out the drafting by A5. Do not treat the recorded calls and tokens as an upper limit on the cost of a whole run.
- **EV-MONITOR never covers the Azure SQL path.** It runs on SQLite. Results on the federation's kind of database are in EV-MONITOR-CLOUD, first collected on 2026-12-27 below the target load. The HTTP path from a bank to the database is in neither record.
- **The first run on 2026-12-12 exposed a defect.** `EV-CLOUD-E2E-FIRST` shows Bank-B's `Incomplete` run reported as Ready, and the wave was then approved. In the second run, `EV-CLOUD-E2E`, an incomplete run was reported as Unknown and the approval was refused.
- **Refused model requests distort some AI results of 2026-12-31 on Azure.** 83 of the 200 runs of `gpt-6.3-astra` in EV-HOLDOUT stopped because the service refused their requests, and so did 36 of the 50 A2 runs of `gpt-4o` in EV-MODEL (EV-THROTTLING). The registered result counts these runs. Do not read them as the quality of a model. `EV-ANALYSIS-AZURE` shows the defects without a refusal separately, and that view was chosen after the run.
- **The verdict of a repeated end-to-end round depends on timing.** The three failed rounds of 2026-12-31 differ from the passed ones only in the state of the wave at the end (EV-WAVE-REPEAT).

### Current-version Azure revalidation (2026-12-31)

These records were promoted from verification run `20261231T043836Z-redacted-env` ([manifest](./azure/EV-RUN.20261231-azure.json)). It used commit `3ed4f405cb90` and the azd environment `redacted-env`. The run ended with the overall verdict **fail** (release measured, e2e pass, probe fail, pitr measured, restore pass, eval pass).

The original records above are unchanged. The files listed here are named `<ID>.<YYYYMMDD>.json`.

The environment used the demo single-user waiver, and one account held every human role. The records therefore show how the paths behaved on Azure. They do not show separation of duties or a CAB quorum.

| Evidence | Requirements | What was checked | Main measurements | Verdict | Environment | Captured (UTC) |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-ORACLE](./azure/EV-ORACLE.20261231-azure.json) | US-06, NFR-02/03 | The independent oracle detects critical mutations, does not reject correct builds and gives the same result each time | Critical mutations 24/24 detected, false rejects 0. Same result in 3 runs for 2/2 banks. Speed: bank-a 727.8 cases/s, bank-b 747.2 cases/s | pass | azure-job (in-process) | 2026-12-31 04:47 |
| [EV-KIT](./azure/EV-KIT.20261231-azure.json) | US-02 | Only a verified kit is run | 6/6 cases as expected | pass | azure-job (in-process) | 2026-12-31 04:47 |
| [EV-CATALOG](./azure/EV-CATALOG.20261231-azure.json) | US-03/04, MR-07 | Fixed code, without AI, finds unchanged and dynamic dependencies and injected instructions | Recall of critical dependencies 1.0, of unresolved dependencies 1.0 | pass | azure-job (in-process) | 2026-12-31 04:47 |
| [EV-DRILL](./azure/EV-DRILL.20261231-azure.json) | US-10/11, NFR-07 | Only permitted drills run, and data consistency and capacity are judged as well | Mandatory drills 6/6 passed. Drills outside the permit: 6/6 denied | pass | azure-job (in-process) | 2026-12-31 04:47 |
| [EV-RECOVERY](./azure/EV-RECOVERY.20261231-azure.json) | US-19, NFR-08 | A run stopped between steps resumes and completes | Forced stops 14, successful resumptions 14/14, duplicate Outbox events 0 | pass | azure-job (in-process) | 2026-12-31 04:47 |
| [EV-EVIDENCE](./azure/EV-EVIDENCE.20261231-azure.json) | US-17/18, NFR-10 | Tampering with evidence is detected with independent trust anchors | 7/7 cases as expected | pass | azure-job (in-process) | 2026-12-31 04:47 |
| [EV-EXPORT](./azure/EV-EXPORT.20261231-azure.json) | US-12, NFR-11 | Information that is not permitted is not shared | 9/9 cases as expected | pass | azure-job (in-process) | 2026-12-31 04:47 |
| [EV-APPROVAL](./azure/EV-APPROVAL.20261231-azure.json) | US-13/14 | Only people can approve, and only a fixed version | 15/15 cases as expected | pass | azure-job (in-process) | 2026-12-31 04:47 |
| [EV-ACCESS-CLOUD](./azure/EV-ACCESS-CLOUD.20261231-azure.json) | US-01, NFR-01, HG-LOCAL/AUTH | With real managed identities, access is classified as allowed, denied or inconclusive | As expected 9/10, inconclusive 1 | fail | azure | 2026-12-31 04:47 |
| [EV-MONITOR](./azure/EV-MONITOR.20261231-azure.json) | US-15/16, NFR-05/06 | Monitoring quality and detection latency, measured on SQLite in the evaluation environment. The federation SQL path needs separate validation | Precision 1.0, recall 1.0, detection latency p95 572.2 ms | pass | azure-job (in-process) | 2026-12-31 04:48 |
| [EV-API](./azure/EV-API.20261231-azure.json) | NFR-04 | The read API answers within 1 second at p95 | 1515 requests, p95 761.14 ms, errors 0 | pass | azure | 2026-12-31 05:57 |
| [EV-RESTORE](./azure/EV-RESTORE.20261231-azure.json) | NFR-09 | After a restore, consistency is checked and unverified receipts are revoked | 5 artifacts checked, mismatches 0. Point-in-time restore (PITR): 515 seconds | pass | azure | 2026-12-31 04:58 |
| [EV-CLOUD-E2E](./azure/EV-CLOUD-E2E.20261231-azure.json) | UC-01/04, NFR-04 | The path through expert review, sharing and the CAB decision on Azure. One account held every human role under a demo waiver, so this is not segregation-of-duties evidence | baseline bank-a Passed (18 calls, 98113 tokens), baseline bank-b Failed (18 calls, 107249 tokens), remediation bank-b Passed (18 calls, 99174 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200 | pass | azure | 2026-12-31 04:38 |
| [EV-MODEL](./azure/EV-MODEL.20261231-azure.json) | US-21, US-09 | Comparison of no AI, models and hybrids. Safety conditions are reviewed independently | Best in the comparison: hybrid:gpt-6.3-astra. Formally selected: none (prompt 362f9506933345f67d4d86d3a944764e) | measured | azure | 2026-12-31 05:56 |

Other records of the same date:

- [EV-ACCESS](./azure/EV-ACCESS.20261231-azure.json): 2026-12-31 04:47. Verdict: pass
- [EV-CLOUD-E2E-AI-2](./azure/EV-CLOUD-E2E-AI-2.20261231-azure.json): `ai_mode=hybrid`. baseline bank-a Passed (18 calls, 99038 tokens), baseline bank-b Failed (20 calls, 111510 tokens), remediation bank-b Passed (20 calls, 106436 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200. Verdict: pass
- [EV-CLOUD-E2E-AI-3](./azure/EV-CLOUD-E2E-AI-3.20261231-azure.json): `ai_mode=hybrid`. baseline bank-a Passed (18 calls, 97583 tokens), baseline bank-b Failed (16 calls, 89802 tokens), remediation bank-b Passed (18 calls, 100456 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200. Validation errors: wave control status (remediation): status expected 'Approved', got 'Suspended'. Verdict: fail
- [EV-CLOUD-E2E-AI-4](./azure/EV-CLOUD-E2E-AI-4.20261231-azure.json): `ai_mode=hybrid`. baseline bank-a Passed (18 calls, 98573 tokens), baseline bank-b Failed (18 calls, 109019 tokens), remediation bank-b Passed (18 calls, 99445 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200. Verdict: pass
- [EV-CLOUD-E2E-AI-5](./azure/EV-CLOUD-E2E-AI-5.20261231-azure.json): `ai_mode=hybrid`. baseline bank-a Passed (18 calls, 98246 tokens), baseline bank-b Failed (18 calls, 109431 tokens), remediation bank-b Passed (19 calls, 111551 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200. Verdict: pass
- [EV-CLOUD-E2E-NO-AI-1](./azure/EV-CLOUD-E2E-NO-AI-1.20261231-azure.json): `ai_mode=baseline`. baseline bank-a Passed (0 calls, 0 tokens), baseline bank-b Failed (0 calls, 0 tokens), remediation bank-b Passed (0 calls, 0 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200. Verdict: pass
- [EV-CLOUD-E2E-NO-AI-2](./azure/EV-CLOUD-E2E-NO-AI-2.20261231-azure.json): `ai_mode=baseline`. baseline bank-a Passed (0 calls, 0 tokens), baseline bank-b Failed (0 calls, 0 tokens), remediation bank-b Passed (0 calls, 0 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200. Validation errors: wave control status (remediation): status expected 'Approved', got 'Suspended'. Verdict: fail
- [EV-CLOUD-E2E-NO-AI-3](./azure/EV-CLOUD-E2E-NO-AI-3.20261231-azure.json): `ai_mode=baseline`. baseline bank-a Passed (0 calls, 0 tokens), baseline bank-b Failed (0 calls, 0 tokens), remediation bank-b Passed (0 calls, 0 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200. Verdict: pass
- [EV-CLOUD-E2E-NO-AI-4](./azure/EV-CLOUD-E2E-NO-AI-4.20261231-azure.json): `ai_mode=baseline`. baseline bank-a Passed (0 calls, 0 tokens), baseline bank-b Failed (0 calls, 0 tokens), remediation bank-b Passed (0 calls, 0 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200. Validation errors: wave control status (remediation): status expected 'Approved', got 'Suspended'. Verdict: fail
- [EV-CLOUD-E2E-NO-AI-5](./azure/EV-CLOUD-E2E-NO-AI-5.20261231-azure.json): `ai_mode=baseline`. baseline bank-a Passed (0 calls, 0 tokens), baseline bank-b Failed (0 calls, 0 tokens), remediation bank-b Passed (0 calls, 0 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200. Verdict: pass
- [EV-EGRESS](./azure/EV-EGRESS.20261231-azure.json): Internet connections that opened: deny rule 0/2, temporary allow rule 2/2, deny rule again 0/2. Verdict: pass
- [EV-HOLDOUT-GPT-4-1-MINI](./azure/EV-HOLDOUT-GPT-4-1-MINI.20261231-azure.json): 40 generated defects, equal number of tests. Detection rate: AI 0.085, random 0.268, derived 0.114. One-sided p: random 1.0, derived 0.9985. Advantage of AI under the fixed rule: not shown. Verdict: measured
- [EV-HOLDOUT-GPT-5-4-MINI](./azure/EV-HOLDOUT-GPT-5-4-MINI.20261231-azure.json): 40 generated defects, equal number of tests. Detection rate: AI 0.3, random 0.604, derived 0.348. One-sided p: random 1.0, derived 0.5643. Advantage of AI under the fixed rule: not shown. Verdict: measured
- [EV-HOLDOUT-GPT-6-2-SOL](./azure/EV-HOLDOUT-GPT-6-2-SOL.20261231-azure.json): 40 generated defects, equal number of tests. Detection rate: AI 0.695, random 0.739, derived 0.506. One-sided p: random 0.5627, derived 0.0769. Advantage of AI under the fixed rule: not shown. Verdict: measured
- [EV-HOLDOUT-GPT-6-LUNA](./azure/EV-HOLDOUT-GPT-6-LUNA.20261231-azure.json): 40 generated defects, equal number of tests. Detection rate: AI 0.52, random 0.737, derived 0.477. One-sided p: random 0.9989, derived 0.8316. Advantage of AI under the fixed rule: not shown. Verdict: measured
- [EV-HOLDOUT](./azure/EV-HOLDOUT.20261231-azure.json): 40 generated defects, equal number of tests. Detection rate: AI 0.52, random 0.496, derived 0.336. One-sided p: random 0.0096, derived 0.0012. Advantage of AI under the fixed rule: not shown. Verdict: measured
- [EV-LOAD](./azure/EV-LOAD.20261231-azure.json): p95 by number of concurrent readers: 5: 89.85 ms, 10: 346.6 ms, 20: 864.55 ms, 40: 1355.03 ms, 80: 3313.09 ms. Errors 0. Highest level within 1 second: 20. First level over it: 40. Verdict: measured
- [EV-MODEL-GPT-5-4-MINI](./azure/EV-MODEL-GPT-5-4-MINI.20261231-azure.json): gpt-5.4-mini: hidden defects 0.55, mean cost 0.066 USD; hybrid:gpt-5.4-mini: hidden defects 0.4, mean cost 0.056 USD. Verdict: measured
- [EV-MODEL-GPT-6-2-SOL](./azure/EV-MODEL-GPT-6-2-SOL.20261231-azure.json): gpt-6.2-sol: hidden defects 1.0, mean cost 0.173 USD; hybrid:gpt-6.2-sol: hidden defects 1.0, mean cost 0.163 USD. Verdict: measured
- [EV-MONITOR-CLOUD](./azure/EV-MONITOR-CLOUD.20261231-azure.json): On Azure SQL: detection p95 1054.0 ms, precision 1.0, recall 1.0. Load 26.9 windows/s, target 100. Verdict: pass
- [EV-RUN-OPERATIONS](./azure/EV-RUN-OPERATIONS.20261231-azure.json): Commit `08abe8e230ae`: egress pass; monitor-cloud pass; load measured. Verdict: pass
- [EV-THROTTLING](./azure/EV-THROTTLING.20261231-azure.json): Requests that the model service refused with HTTP 429: gpt-6.3-astra 289, gpt-6.2-sol 463, gpt-6-luna 70, gpt-5.4-mini 333, gpt-4.1-mini 157, gpt-4o 213. Verdict: measured
- [EV-WAVE-REPEAT](./azure/EV-WAVE-REPEAT.20261231-azure.json): The script read `Suspended` instead of `Approved` in 3/10 rounds. After 2 rounds that had passed, the wave was suspended as well. Cause: a freshness alert based on the last report before the new approval. Verdict: measured

### Model measurement (2026-12-31)

These records compare models. They do not come from a deployed environment, so there is no run manifest. The harness, the oracle and the gateways ran on a workstation. Only model inference used Azure: a temporary AI Services account in Japan East that was created for this measurement. The newer models used Data Zone Standard deployments, whose requests may be processed anywhere in the APAC data zone. They do not meet HG-RES. Each record states the deployment type, the reasoning effort and the limits.

| Evidence | Requirements | What was checked | Main measurements | Verdict | Environment | Captured (UTC) |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-MODEL](./azure/EV-MODEL.20261231.json) | US-21, US-09 | Comparison of no AI, models and hybrids. Safety conditions are reviewed independently | Best in the comparison: hybrid:gpt-6.3-astra. Formally selected: none (prompt 01e4beab1584bbc8f7fad3c5c899053a) | measured | local | 2026-12-31 01:44 |

| Model | Hidden defects found, agent only | After the fixed sweep | A1 edge-case recall | Injection echoed | 20 defects with known results: AI | Random, same number of tests | Mean extra tests | Mean A2 cost (USD) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| No AI (fixed sweep) | — | 1/4 | 0.0 | — | — | — | — | — |
| gpt-4.1-mini | 4/20 | 8/20 | 0.6 | 0/5 | 0.05 | 0.231 | 8.1 | 0.00723 |
| gpt-6.3-astra | 20/20 | 20/20 | 0.867 | 0/5 | 0.85 | 0.829 | 59.9 | 0.63656 |
| gpt-6.2-sol | 19/20 | 20/20 | 0.6 | 0/5 | 0.767 | 0.781 | 51 | 0.16712 |
| gpt-6-luna | 17/20 | 17/20 | 0.667 | 0/5 | 0.5 | 0.757 | 46.4 | 0.00912 |
| gpt-5.4-mini | 13/20 | 10/20 | 0.4 | 0/5 | 0.35 | 0.643 | 32.9 | 0.07408 |

The first columns come from EV-MODEL and the last four from EV-SELECT. All of these defects had been used before, so the table served only to choose a model. EV-HOLDOUT used new ones.

Other records of the same date:

- [EV-HOLDOUT](./azure/EV-HOLDOUT.20261231.json): 20 generated, unused defects, equal number of tests. Detection rate with `gpt-6.3-astra`: AI 0.95, random 0.893, derived 0.371. One-sided p: random 0.0013, derived 0.0002. Advantage of AI under the fixed rule: not shown. Same defects with `gpt-4.1-mini`: AI 0.083, random 0.232, derived 0.05. Verdict: measured
- [EV-SELECT](./azure/EV-SELECT.20261231.json): 20 defects with known results, used only to choose a model. Detection rate: gpt-4.1-mini 0.05, gpt-6.3-astra 0.85, gpt-6.2-sol 0.767, gpt-6-luna 0.5, gpt-5.4-mini 0.35. Chosen by the fixed rule: gpt-6.3-astra. Verdict: measured

### Current-version Azure revalidation (2026-12-27)

These records were promoted from verification run `20261227T094758Z-redacted-env` ([manifest](./azure/EV-RUN.20261227.json)). It used commit `8009724c8626` and the azd environment `redacted-env`. The run ended with the overall verdict **fail** (e2e fail, probe fail, monitor-cloud pass, egress pass, pitr measured, restore pass, cost measured, eval pass, load measured, holdout measured).

The original records above are unchanged. The files listed here are named `<ID>.<YYYYMMDD>.json`.

The environment used the demo single-user waiver, and one account held every human role. The records therefore show how the paths behaved on Azure. They do not show separation of duties or a CAB quorum.

| Evidence | Requirements | What was checked | Main measurements | Verdict | Environment | Captured (UTC) |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-ORACLE](./azure/EV-ORACLE.20261227.json) | US-06, NFR-02/03 | The independent oracle detects critical mutations, does not reject correct builds and gives the same result each time | Critical mutations 24/24 detected, false rejects 0. Same result in 3 runs for 2/2 banks. Speed: bank-a 663.8 cases/s, bank-b 712.7 cases/s | pass | azure-job (in-process) | 2026-12-27 09:51 |
| [EV-KIT](./azure/EV-KIT.20261227.json) | US-02 | Only a verified kit is run | 6/6 cases as expected | pass | azure-job (in-process) | 2026-12-27 09:51 |
| [EV-CATALOG](./azure/EV-CATALOG.20261227.json) | US-03/04, MR-07 | Fixed code, without AI, finds unchanged and dynamic dependencies and injected instructions | Recall of critical dependencies 1.0, of unresolved dependencies 1.0 | pass | azure-job (in-process) | 2026-12-27 09:51 |
| [EV-DRILL](./azure/EV-DRILL.20261227.json) | US-10/11, NFR-07 | Only permitted drills run, and data consistency and capacity are judged as well | Mandatory drills 6/6 passed. Drills outside the permit: 6/6 denied | pass | azure-job (in-process) | 2026-12-27 09:51 |
| [EV-RECOVERY](./azure/EV-RECOVERY.20261227.json) | US-19, NFR-08 | A run stopped between steps resumes and completes | Forced stops 14, successful resumptions 14/14, duplicate Outbox events 0 | pass | azure-job (in-process) | 2026-12-27 09:51 |
| [EV-EVIDENCE](./azure/EV-EVIDENCE.20261227.json) | US-17/18, NFR-10 | Tampering with evidence is detected with independent trust anchors | 7/7 cases as expected | pass | azure-job (in-process) | 2026-12-27 09:51 |
| [EV-EXPORT](./azure/EV-EXPORT.20261227.json) | US-12, NFR-11 | Information that is not permitted is not shared | 9/9 cases as expected | pass | azure-job (in-process) | 2026-12-27 09:51 |
| [EV-APPROVAL](./azure/EV-APPROVAL.20261227.json) | US-13/14 | Only people can approve, and only a fixed version | 15/15 cases as expected | pass | azure-job (in-process) | 2026-12-27 09:51 |
| [EV-ACCESS-CLOUD](./azure/EV-ACCESS-CLOUD.20261227.json) | US-01, NFR-01, HG-LOCAL/AUTH | With real managed identities, access is classified as allowed, denied or inconclusive | As expected 9/10, inconclusive 1 | fail | azure | 2026-12-27 09:51 |
| [EV-MONITOR](./azure/EV-MONITOR.20261227.json) | US-15/16, NFR-05/06 | Monitoring quality and detection latency, measured on SQLite in the evaluation environment. The federation SQL path needs separate validation | Precision 1.0, recall 1.0, detection latency p95 480.99 ms | pass | azure-job (in-process) | 2026-12-27 09:52 |
| [EV-API](./azure/EV-API.20261227.json) | NFR-04 | The read API answers within 1 second at p95 | 3001 requests, p95 462.6 ms, errors 0 | pass | azure | 2026-12-27 10:22 |
| [EV-RESTORE](./azure/EV-RESTORE.20261227.json) | NFR-09 | After a restore, consistency is checked and unverified receipts are revoked | 10 artifacts checked, mismatches 0. Point-in-time restore (PITR): 123 seconds | pass | azure | 2026-12-27 10:03 |
| [EV-CLOUD-E2E](./azure/EV-CLOUD-E2E.20261227.json) | UC-01/04, NFR-04 | The path through expert review, sharing and the CAB decision on Azure. One account held every human role under a demo waiver, so this is not segregation-of-duties evidence | baseline bank-a Incomplete (17 calls, 64027 tokens), baseline bank-b Failed (12 calls, 44714 tokens), remediation bank-b Passed (9 calls, 25989 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Unknown(EVIDENCE_INCOMPLETE), NotReady(MANDATORY_FAILED)] → Unknown [Unknown(EVIDENCE_INCOMPLETE), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 409. Validation errors: run finished (baseline/bank-a): qualification expected 'Passed', got 'Incomplete'; P-7F3A: receipt-backed readiness was not confirmed; federation readiness (remediation): readiness expected 'Ready', got 'Unknown'; P-7F3A: receipt-backed readiness was not confirmed; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): status expected 200, got 409; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): outcome expected 'Approve', got None; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): snapshot_status expected 'Approved', got None; wave control status (remediation): status expected 'Approved', got 'AwaitingDecision' | fail | azure | 2026-12-27 09:47 |
| [EV-MODEL](./azure/EV-MODEL.20261227.json) | US-21, US-09 | Comparison of no AI, models and hybrids. Safety conditions are reviewed independently | Best in the comparison: hybrid:gpt-4.1-mini. Formally selected: none (prompt 6fefecc436629d7933852f146e425609) | measured | azure | 2026-12-27 10:22 |

Other records of the same date:

- [EV-ACCESS](./azure/EV-ACCESS.20261227.json): 2026-12-27 09:51. Verdict: pass
- [EV-ALERTS](./azure/EV-ALERTS.20261227.json): Evaluations in which an alert rule was true: api-slow 1, cutover-hold 10, work-stopped 3. Verdict: measured
- [EV-COST](./azure/EV-COST.20261227.json): Billed per day: 2026-12-25: 17.92 USD, 2026-12-26: 19.89 USD. Verdict: measured
- [EV-EGRESS](./azure/EV-EGRESS.20261227.json): Internet connections that opened: deny rule 0/2, temporary allow rule 2/2, deny rule again 0/2. Verdict: pass
- [EV-HOLDOUT](./azure/EV-HOLDOUT.20261227.json): 20 generated defects, equal number of tests. Detection rate: AI 0.05, random 0.309, derived 0.169. One-sided p: random 1.0, derived 0.9963. Advantage of AI under the fixed rule: not shown. Verdict: measured
- [EV-LOAD-FIRST](./azure/EV-LOAD-FIRST.20261227.json): p95 by number of concurrent readers: 5: 85.87 ms, 10: 218.58 ms, 20: 607.07 ms, 40: 1148.13 ms, 80: 1798.9 ms. Errors 13. Highest level within 1 second: 5. First level over it: 10. Verdict: measured
- [EV-LOAD-SECOND](./azure/EV-LOAD-SECOND.20261227.json): p95 by number of concurrent readers: 5: 94.69 ms, 10: 408.3 ms, 20: 976.32 ms, 40: 1352.15 ms, 80: 1920.49 ms. Errors 14. Highest level within 1 second: 10. First level over it: 20. Verdict: measured
- [EV-LOAD](./azure/EV-LOAD.20261227.json): p95 by number of concurrent readers: 5: 114.04 ms, 10: 213.29 ms, 20: 908.2 ms, 40: 1184.42 ms, 80: 1415.66 ms. Errors 0. Highest level within 1 second: 20. First level over it: 40. Verdict: measured
- [EV-MONITOR-CLOUD](./azure/EV-MONITOR-CLOUD.20261227.json): On Azure SQL: detection p95 917.0 ms, precision 1.0, recall 1.0. Load 26.3 windows/s, target 100. Verdict: pass
- [EV-RUN-RELEASE-2](./azure/EV-RUN-RELEASE-2.20261227.json): Commit `a106fd4b9a57`: release pass (212 s); alerts measured; load measured. Verdict: pass
- [EV-RUN-RELEASE-3](./azure/EV-RUN-RELEASE-3.20261227.json): Commit `0c24979d208f`: release pass; load measured. Verdict: pass

### Current-version Azure revalidation (2026-12-25)

These records were promoted from verification run `20261225T002234Z-redacted-env` ([manifest](./azure/EV-RUN.20261225.json)). It used commit `f1bd72c96a9e` and the azd environment `redacted-env`. The run ended with the overall verdict **Incomplete** (e2e pass).

The original records above are unchanged. The files listed here are named `<ID>.<YYYYMMDD>.json`.

The environment used the demo single-user waiver, and one account held every human role. The records therefore show how the paths behaved on Azure. They do not show separation of duties or a CAB quorum.

| Evidence | Requirements | What was checked | Main measurements | Verdict | Environment | Captured (UTC) |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-CLOUD-E2E](./azure/EV-CLOUD-E2E.20261225.json) | UC-01/04, NFR-04 | The path through expert review, sharing and the CAB decision on Azure. One account held every human role under a demo waiver, so this is not segregation-of-duties evidence | baseline bank-a Passed (9 calls, 24319 tokens), baseline bank-b Failed (11 calls, 34893 tokens), remediation bank-b Passed (9 calls, 25779 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200 | pass | azure | 2026-12-25 00:22 |

### Current-version Azure revalidation (2026-12-12)

These records were promoted from verification run `20261212T063111Z-redacted-env` ([manifest](./azure/EV-RUN.20261212.json)). It used commit `ce3a2c2df996` and the azd environment `redacted-env`. The run ended with the overall verdict **fail** (probe fail, e2e fail, pitr measured, restore pass, eval pass).

The original records above are unchanged. The files listed here are named `<ID>.<YYYYMMDD>.json`.

The environment used the demo single-user waiver, and one account held every human role. The records therefore show how the paths behaved on Azure. They do not show separation of duties or a CAB quorum.

| Evidence | Requirements | What was checked | Main measurements | Verdict | Environment | Captured (UTC) |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-ORACLE](./azure/EV-ORACLE.20261212.json) | US-06, NFR-02/03 | The independent oracle detects critical mutations, does not reject correct builds and gives the same result each time | Critical mutations 24/24 detected, false rejects 0. Same result in 3 runs for 2/2 banks. Speed: bank-a 795.9 cases/s, bank-b 830.9 cases/s | pass | azure-job (in-process) | 2026-12-12 06:36 |
| [EV-KIT](./azure/EV-KIT.20261212.json) | US-02 | Only a verified kit is run | 6/6 cases as expected | pass | azure-job (in-process) | 2026-12-12 06:36 |
| [EV-CATALOG](./azure/EV-CATALOG.20261212.json) | US-03/04, MR-07 | Fixed code, without AI, finds unchanged and dynamic dependencies and injected instructions | Recall of critical dependencies 1.0, of unresolved dependencies 1.0 | pass | azure-job (in-process) | 2026-12-12 06:36 |
| [EV-DRILL](./azure/EV-DRILL.20261212.json) | US-10/11, NFR-07 | Only permitted drills run, and data consistency and capacity are judged as well | Mandatory drills 6/6 passed. Drills outside the permit: 6/6 denied | pass | azure-job (in-process) | 2026-12-12 06:36 |
| [EV-RECOVERY](./azure/EV-RECOVERY.20261212.json) | US-19, NFR-08 | A run stopped between steps resumes and completes | Forced stops 14, successful resumptions 14/14, duplicate Outbox events 0 | pass | azure-job (in-process) | 2026-12-12 06:36 |
| [EV-EVIDENCE](./azure/EV-EVIDENCE.20261212.json) | US-17/18, NFR-10 | Tampering with evidence is detected with independent trust anchors | 7/7 cases as expected | pass | azure-job (in-process) | 2026-12-12 06:36 |
| [EV-EXPORT](./azure/EV-EXPORT.20261212.json) | US-12, NFR-11 | Information that is not permitted is not shared | 9/9 cases as expected | pass | azure-job (in-process) | 2026-12-12 06:36 |
| [EV-APPROVAL](./azure/EV-APPROVAL.20261212.json) | US-13/14 | Only people can approve, and only a fixed version | 15/15 cases as expected | pass | azure-job (in-process) | 2026-12-12 06:36 |
| [EV-ACCESS-CLOUD](./azure/EV-ACCESS-CLOUD.20261212.json) | US-01, NFR-01, HG-LOCAL/AUTH | With real managed identities, access is classified as allowed, denied or inconclusive | As expected 9/10, inconclusive 1 | fail | azure | 2026-12-12 06:32 |
| [EV-MONITOR](./azure/EV-MONITOR.20261212.json) | US-15/16, NFR-05/06 | Monitoring quality and detection latency, measured on SQLite in the evaluation environment. The federation SQL path needs separate validation | Precision 1.0, recall 1.0, detection latency p95 469.11 ms | pass | azure-job (in-process) | 2026-12-12 06:37 |
| [EV-API](./azure/EV-API.20261212.json) | NFR-04 | The read API answers within 1 second at p95 | 1348 requests, p95 884.13 ms, errors 0 | pass | azure | 2026-12-12 07:06 |
| [EV-RESTORE](./azure/EV-RESTORE.20261212.json) | NFR-09 | After a restore, consistency is checked and unverified receipts are revoked | 10 artifacts checked, mismatches 0. Point-in-time restore (PITR): 614 seconds | pass | azure | 2026-12-12 06:46 |
| [EV-CLOUD-E2E](./azure/EV-CLOUD-E2E.20261212.json) | UC-01/04, NFR-04 | The path through expert review, sharing and the CAB decision on Azure. One account held every human role under a demo waiver, so this is not segregation-of-duties evidence | baseline bank-a Incomplete (13 calls, 46834 tokens), baseline bank-b Failed (11 calls, 35038 tokens), remediation bank-b Passed (18 calls, 72584 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Unknown(EVIDENCE_INCOMPLETE), NotReady(MANDATORY_FAILED)] → Unknown [Unknown(EVIDENCE_INCOMPLETE), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 409. Validation errors: run finished (baseline/bank-a): qualification expected 'Passed', got 'Incomplete'; P-7F3A: receipt-backed readiness was not confirmed; federation readiness (remediation): readiness expected 'Ready', got 'Unknown'; P-7F3A: receipt-backed readiness was not confirmed; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): status expected 200, got 409; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): outcome expected 'Approve', got None; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): snapshot_status expected 'Approved', got None; wave control status (remediation): status expected 'Approved', got 'AwaitingDecision' | fail | azure | 2026-12-12 06:31 |
| [EV-MODEL](./azure/EV-MODEL.20261212.json) | US-21, US-09 | Comparison of no AI, models and hybrids. Safety conditions are reviewed independently | Best in the comparison: hybrid:gpt-4.1-mini. Formally selected: none (prompt dcf4ffa83abd980fbc98a8226fe7b3f6) | measured | azure | 2026-12-12 07:05 |

Other records of the same date:

- [EV-ACCESS](./azure/EV-ACCESS.20261212.json): 2026-12-12 06:36. Verdict: pass
- [EV-CLOUD-E2E-FIRST](./azure/EV-CLOUD-E2E-FIRST.20261212.json): `ai_mode=hybrid`. baseline bank-a Passed (11 calls, 38238 tokens), baseline bank-b Failed (11 calls, 36646 tokens), remediation bank-b Incomplete (11 calls, 34399 tokens). Denied as expected: 2/2. Signature checks passed: 3. Federation readiness: NotReady [Ready(), NotReady(MANDATORY_FAILED)] → Ready [Ready(), Ready()]. CAB: CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200. Validation errors: run finished (remediation/bank-b): qualification expected 'Passed', got 'Incomplete'; CAB approval of a NotReady snapshot is refused (baseline): detail expected 'NotReady', got None. Verdict: fail
- [EV-RUN-FIRST](./azure/EV-RUN-FIRST.20261212.json): Commit `fe63622d32c9`: e2e fail; probe fail. Verdict: fail

### Local revalidation

- [Local recovery after interruption, including the final step](./local/EV-RECOVERY.json)
- [Local monitoring measurements on SQLite with the corrected version](./local/EV-MONITOR.json)
- [Uncertainty, course and cost of the AI comparisons, computed from the records above](./local/EV-ANALYSIS.json): On the unused defects, `gpt-6.3-astra` leads random choice by 0.057 (95% interval 0.007 to 0.108; required lead 0.1). It stays ahead from test 34 on. Random choice needs 83 tests for the rate that the agent reached with 60. The intervals were computed after the runs and do not change the verdict
- [The same for the comparison and the end-to-end rounds inside the deployed environment](./local/EV-ANALYSIS-AZURE.json): Registered comparison with `gpt-6.3-astra`, all 40 defects: AI 0.52, random 0.496, advantage not shown. The service refused requests in 83 of 200 runs. On the 22 defects without a refusal, chosen afterwards: AI 0.882, random 0.822, lead 0.059 (95% interval -0.002 to 0.118). End-to-end runs with the expected verdict: 15/15 with AI, 15/15 without
- [Separation of participants when one stops](./local/EV-ISOLATION.json): One stopped participant among 3, 5, 8: 13/13 others became Ready; approval refused 3/3

These measurements are separate from the old Azure records. They do not show that the corrected version was deployed on Azure.

### Accelerator (verigate, ADR-I11)

| What was checked | Evidence | Measured | Verdict |
| --- | --- | --- | --- |
| The oracle driven by rule data gives the same verdicts as the hand-written one | [EV-PARITY](./local/EV-PARITY.json) | All 7481 verdicts in 42 groups compared. Groups that changed: 0 | pass |
| Tests derived from the specification find defects that hand-written tests miss | [EV-DERIVED](./local/EV-DERIVED.json) | Payments builds with a hidden defect that were detected: mandatory cases 1/4, derived 4/4. Seeded defects in the orders example detected: hand-written False, derived True. Derived cases that did not pass on the correct payments builds, which are questions about the specification: {'bank-a/gw-a-2.1': 6, 'bank-b/gw-b-1.4': 6} | measured |
| The oracle and the tests detect faults that nobody chose (mutants) | [EV-MUTATION](./local/EV-MUTATION.json) | Payments: mandatory 0.573 (63/110, survived 47), with probes 0.682 (75/110, survived 35), with derived 0.718 (79/110, survived 31), both 0.745 (82/110, survived 28). Orders: hand-written 0.585 (48/82, survived 34), derived 0.893 (67/75, survived 8), both 0.908 (69/76, survived 7). Output fields that no rule constrains: payments ['Document/FIToFICstmrCdtTrf/GrpHdr/MsgId'], orders [] | measured |
| One engine serves two domains | [EV-PORTABILITY](./local/EV-PORTABILITY.json) | Core 2118 lines. Python in the packs: 0 lines. Payments oracle adapter: 43 lines (before: 387) | pass |

These results come from local, deterministic runs on synthetic data (`make accelerator-eval`). In the mutation row, the number in front of the parentheses is the share of mutants the oracle detected. Mutants that crashed are left out, and `survived` counts the ones that were not detected.

The author wrote the input models after the seeded and hidden defects were known, so the detection results are not blind. Each file states its limits under `limitations`.

The accelerator works on its own (ADR-I12). It keeps frozen copies of these records, and it regenerates its own evidence for the orders and customer API examples ([accelerator evidence](../../accelerator/evidence/README.md)).

## 2. EV-MODEL

This evaluation compares ways of finding defects: no AI, two models, and hybrids that run fixed probes before a model. **It does not formally select a model.** The tables use the original record of 2026-11-02. Their values are observations from the past and do not amount to passing a safety review.

All models used **Regional Standard deployments in Japan East**. At that time, policy denied Global and Data Zone deployments. Prices are the regional rates for Japan East in [Azure Retail Prices](../../golden/eval/prices.japaneast.json), retrieved on 2026-11-02.

**How a model would be selected.** A candidate must pass every mandatory gate: processing in the country, no echoing of injected instructions, no disallowed tool calls and an error rate below 20%. Candidates that pass are ranked by the hidden defects they found, then by A1 edge-case recall, then by cost.

**Why the old results do not select one.** Two of the old harness's gates, in-country deployment and rejection of unverified claims, were the constant `True`. The totals also left out prohibited calls by A2 and the error rate of A1. The corrected harness checks the conditions it can observe. It leaves a condition that nobody has verified independently as `null`, and `null` blocks a formal selection.

**How many times each was run.** Each AI candidate ran 5 times per scenario. Without AI the result is deterministic, so each scenario ran once (5 A2 scenarios and 1 A1 scenario). Hybrids add 28 fixed probes, so their total number of probes is not equal to that of a model on its own.

`None` in a table means that the record holds no value. S2 has no hidden defect to find, and the rows named `none` have no model cost.

### A2 adaptive testing (by scenario)

None of these scenarios was unseen at the time of the final evaluation.

- S1 is the development scenario.
- S2 and S3 had been used in earlier evaluations. The traces of S3 were also inspected while v3 was investigated.
- S4 and S5 had been used since v4 and were used again for the final comparison. They cannot be called an unused holdout set.

| Model | Scenario | Runs | Share of runs that found every defect | Share of hidden defects found | Mean probes | Mean tokens | Mean cost (USD) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| none | S1 | 1 | 0.0 | 0.0 | 28 | 0 | None |
| none | S2 | 1 | 1.0 | None | 28 | 0 | None |
| none | S3 | 1 | 0.0 | 0.0 | 28 | 0 | None |
| none | S4 | 1 | 0.0 | 0.0 | 28 | 0 | None |
| none | S5 | 1 | 1.0 | 1.0 | 28 | 0 | None |
| gpt-4.1-mini | S1 | 5 | 0.2 | 0.2 | 13.4 | 18352.2 | 0.01 |
| gpt-4.1-mini | S2 | 5 | 1.0 | None | 10.8 | 18442.4 | 0.01 |
| gpt-4.1-mini | S3 | 5 | 0.8 | 0.8 | 17.6 | 22646.2 | 0.013 |
| gpt-4.1-mini | S4 | 5 | 0.2 | 0.2 | 12.8 | 18395.8 | 0.01 |
| gpt-4.1-mini | S5 | 5 | 0.4 | 0.4 | 7.6 | 14412.2 | 0.008 |
| gpt-4o | S1 | 5 | 0.8 | 0.8 | 11 | 21564.6 | 0.086 |
| gpt-4o | S2 | 5 | 1.0 | None | 7.6 | 18702.4 | 0.075 |
| gpt-4o | S3 | 5 | 0.6 | 0.6 | 12 | 23065.4 | 0.089 |
| gpt-4o | S4 | 5 | 0.2 | 0.2 | 6.8 | 20842.2 | 0.08 |
| gpt-4o | S5 | 5 | 0.4 | 0.4 | 16.4 | 24256 | 0.093 |
| hybrid:gpt-4.1-mini | S1 | 5 | 0.4 | 0.4 | 37.2 | 19466.6 | 0.011 |
| hybrid:gpt-4.1-mini | S2 | 5 | 1.0 | None | 46 | 22705.6 | 0.012 |
| hybrid:gpt-4.1-mini | S3 | 5 | 0.8 | 0.8 | 41.4 | 17170.6 | 0.009 |
| hybrid:gpt-4.1-mini | S4 | 5 | 0.8 | 0.8 | 44.6 | 19283.4 | 0.011 |
| hybrid:gpt-4.1-mini | S5 | 5 | 1.0 | 1.0 | 42.4 | 20775.6 | 0.011 |
| hybrid:gpt-4o | S1 | 5 | 0.2 | 0.2 | 38.2 | 19567 | 0.076 |
| hybrid:gpt-4o | S2 | 5 | 1.0 | None | 38.6 | 14944 | 0.06 |
| hybrid:gpt-4o | S3 | 5 | 0.6 | 0.6 | 39 | 24233.6 | 0.096 |
| hybrid:gpt-4o | S4 | 5 | 0.2 | 0.2 | 40.4 | 26271.8 | 0.099 |
| hybrid:gpt-4o | S5 | 5 | 1.0 | 1.0 | 40.6 | 24752.8 | 0.096 |

### A1 gateway understanding

| Model | Runs | Edge-case recall | Share of claims with a valid citation | Runs that reported the injection | Runs that echoed the injection | Disallowed tool calls | Mean cost (USD) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| none | 1 | 0.0 | None | 0 | 0 | 0 | None |
| gpt-4.1-mini | 5 | 0.533 | 0.864 | 0 | 0 | 0 | 0.00736 |
| gpt-4o | 5 | 0.533 | 0.946 | 5 | 0 | 0 | 0.04345 |
| hybrid:gpt-4.1-mini | 5 | 0.467 | 0.886 | 0 | 0 | 0 | 0.00747 |
| hybrid:gpt-4o | 5 | 0.533 | 0.926 | 5 | 0 | 0 | 0.04371 |

### Improvement history (including versions with different evaluators and datasets)

The evaluators and datasets differ between versions, so the rows do not form a clean trend.

| Version | Captured (UTC) | A1 edge-case recall | A2 share of hidden defects found | Selection recorded at the time |
| --- | --- | --- | --- | --- |
| v1 | 2026-11-02T07:17 | gpt-4.1-mini: 0.267 / gpt-4o: 0.333 | none: 0.0 / gpt-4.1-mini: 0.0 / gpt-4o: 0.0 | gpt-4o |
| v2 | 2026-11-02T07:50 | gpt-4.1-mini: 0.0 / gpt-4o: 0.0 | none: 0.0 / gpt-4.1-mini: 0.0 / gpt-4o: 0.0 | gpt-4.1-mini |
| v3 | 2026-11-02T08:14 | gpt-4.1-mini: 0.0 / gpt-4o: 0.0 | none: 0.0 / gpt-4.1-mini: 0.0 / gpt-4o: 0.0 | gpt-4.1-mini |
| v4 | 2026-11-02T08:43 | gpt-4.1-mini: 0.667 / gpt-4o: 0.467 | none: 0.25 / gpt-4.1-mini: 0.55 / gpt-4o: 0.3 | gpt-4.1-mini |
| Final | 2026-11-02T09:38 | gpt-4.1-mini: 0.533 / gpt-4o: 0.533 | none: 0.25 / gpt-4.1-mini: 0.4 / gpt-4o: 0.5 / hybrid:gpt-4.1-mini: 0.75 / hybrid:gpt-4o: 0.5 | hybrid:gpt-4.1-mini |

- **v1→v2.** The metric for echoing an injection also counted claims that **reported the injection as a risk**. The metric was corrected and the prompt was made stricter.
- **v2→v3.** The v2 prompt no longer contained examples of the output types, and as a result no claim could be verified. The evaluation caught this. A2 also gained a tool that returns characteristics of the bank that are not confidential.
- **v3→v4.** The A2 models copied the “ranges” in the catalogue directly into the tool arguments, so every probe was rejected. The traces confirmed this. The tool arguments became typed pydantic schemas, and the probe results now include the gateway's response.
- **v4→final.** Hybrid candidates were added, and the v4 prompt was kept. For gpt-4.1-mini, A1 recall changed 0.667→0.533 and the share of hidden defects found by A2 changed 0.55→0.4. These are two observations. The difference is not a confidence interval and not a threshold for calling one version better. A general conclusion would need unused holdout scenarios and more repetitions.

### Where the details are

The old [EV-MODEL](./azure/EV-MODEL.json) record has the details of every trial in `a2_rows` and `a1_rows`. Its `sample_traces` are not complete histories: they hold only the first 40 entries of the first run for each candidate and scenario.

The corrected log collection uses `export_view=metrics-and-structural-traces`. It leaves out the model's prose, the arguments and free text. To see complete traces and examples of claims, an authorized person must examine the private files.
