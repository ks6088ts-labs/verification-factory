# Evidence

English | [日本語](./README.ja.md)

This page is for anyone who wants to check a number that the toolkit's documents quote. There are two kinds of evidence. You can regenerate the toolkit's own results on your machine. The case-study results are frozen copies: you can check that they are unchanged, but you need the case study's host system to measure them again. All data is synthetic.

One result is in neither group. The white paper and the README report that the same outputs give 12 passes with the right settings, and 8 failures and 4 passes with the default settings. To reproduce it, run the [paired judgements](../docs/verification.md#4-judge-every-participant-with-its-own-settings). It is a control for the configuration, not the seeded-defect experiment in VG-DERIVED.

## Toolkit evidence (regenerated)

The toolkit produces these files from its bundled packs and example systems. It runs locally, with no network, cloud or model calls. The files contain no timestamps, so the output is deterministic and you can check whether it is out of date.

```bash
verigate evaluate --out evidence      # regenerate after changing the core, a pack or an example system
verigate evaluate --check evidence    # fail if any file differs from a fresh run (about a minute)
```

| File | Claim | Result |
| --- | --- | --- |
| [VG-DERIVED](./VG-DERIVED.json) | Suites derived from the input model find seeded defects that hand-authored suites miss | Orders: the 12 hand-authored cases miss the seeded build, and 3 of 75 derived cases fail it. Customer API (with default and family-name-first settings): the 12 hand-authored cases miss the seeded build, and 7 of 52 derived cases fail it. Every derived case passes on both reference builds |
| [VG-MUTATION](./VG-MUTATION.json) | Adding the derived suite raises the oracle's kill rate on mutants nobody chose | Orders: 0.585 (hand-authored), 0.893 (derived), 0.908 (both). Customer API: 0.500, 0.878, 0.878. Every leaf of the sampled outputs is constrained (26 of 26 and 10 of 10). The surviving mutants are listed |
| [VG-PORTABILITY](./VG-PORTABILITY.json) | One core judges every bundled pack, and no pack contains code | Three packs: XML and JSON, different layer names and observation keys, with and without replay and golden files. The packs contain 0 lines of Python |

**Limitation:** these results are not blind. The toolkit's author wrote the packs, input models, example systems and seeded defects, and knew the defects.

## Case-study evidence (frozen)

The toolkit was first built for a case study on a payment rail: a fictional consortium of regional banks that moves a shared gateway to ISO 20022. The files in [case-study/](./case-study/PROVENANCE.json) were measured there. They need that host system to regenerate, so they are kept here as **frozen, byte-identical copies**.

[PROVENANCE.json](./case-study/PROVENANCE.json) records the path in the source repository, SHA-256, capture time, environment and commit of each file. A field is empty where the original record has no value. The toolkit's tests check the digests. Do not edit these files.

| File | What it shows | Environment |
| --- | --- | --- |
| [EV-PARITY](./case-study/EV-PARITY.json) | The declarative engine with the payments pack reproduced all 7,481 verdicts (42 groups) of the hand-written oracle it replaced | local |
| [EV-DERIVED](./case-study/EV-DERIVED.json) | Payments: the 200-case mandatory suite detected 1 of 4 hidden-defect builds, and the 85-case derived suite detected all 4. Six derived cases did not pass on the reference builds either (specification questions) | local |
| [EV-MUTATION](./case-study/EV-MUTATION.json) | The payments kill rate rose from 0.573 (mandatory) to 0.745 (with probes and derived cases). The file also lists survivors and leaf sensitivity | local |
| [EV-PORTABILITY](./case-study/EV-PORTABILITY.json) | The case study's oracle code shrank from 387 lines to a 43-line adapter | local |
| [EV-ORACLE](./case-study/EV-ORACLE.json) | The earlier hand-written oracle detected 24 of 24 seeded mutants, with no false rejects and identical verdicts over three runs. This is true by construction; see the white paper, appendix C | Azure Container Apps job, Japan East |
| [EV-ORACLE, 12 December](./case-study/EV-ORACLE.20261212.json) | The oracle built from this toolkit's engine and payments pack had the same scores as the hand-written one | Azure Container Apps job, Japan East |
| [EV-MODEL](./case-study/EV-MODEL.json) | AI exploration on 2 November. Opportunities to find a hidden defect that were taken: a fixed sweep 1/4, a small model 8/20, the sweep followed by that model 15/20 | Azure Container Apps job, Japan East |
| [EV-MODEL, 12 December](./case-study/EV-MODEL.20261212.json) | The same comparison with a new harness and new prompts: 1/4, 6/20, 10/20 | Azure Container Apps job, Japan East |
| [EV-MODEL, 27 December](./case-study/EV-MODEL.20261227.json) | The same comparison a third time: 1/4, 8/20, 10/20. The November value of 15/20 did not return | Azure Container Apps job, Japan East |
| [EV-HOLDOUT, 27 December](./case-study/EV-HOLDOUT.20261227.json) | 20 new generated defects, three runs each, with the same number of extra tests for every method. Average detection rate: agent 0.05, random choice 0.309, derived tests 0.169. The agent found the defect in 3 of 60 runs and stopped early in 16 | Azure Container Apps job, Japan East |
| [EV-MODEL, 31 December](./case-study/EV-MODEL.20261231.json) | The same comparison with four newer models. After the fixed sweep, gpt-6.3-astra found 20/20 and gpt-4.1-mini 8/20 | Workstation; models on Azure, Japan East account, newer models processed in the APAC data zone |
| [EV-SELECT, 31 December](./case-study/EV-SELECT.20261231.json) | Choice of a model on the 20 defects of 27 December, whose results were known. gpt-6.3-astra had the highest rate, 0.85 | As above |
| [EV-HOLDOUT, 31 December](./case-study/EV-HOLDOUT.20261231.json) | 20 other new defects. With gpt-6.3-astra: agent 0.95, random choice 0.893, derived tests 0.371. The lead over random choice is below the 0.10 required in advance. With gpt-4.1-mini: 0.083, 0.232 and 0.05 | As above |
| [EV-ANALYSIS](./case-study/EV-ANALYSIS.json) | Calculated from the records of 27 and 31 December, without a new run: intervals, the course with a growing number of tests, and costs. Lead of gpt-6.3-astra over random choice 0.057, 95% interval 0.007 to 0.108. It does not change a verdict | local |
| [EV-ACCESS-CLOUD](./case-study/EV-ACCESS-CLOUD.json) | One bank's identity was denied access to another bank's oracle (403), storage, queue, database and Key Vault. The record also counts an inconclusive Internet call as a denial | Azure Container Apps job, Japan East |
| [EV-ACCESS-CLOUD, 12 December](./case-study/EV-ACCESS-CLOUD.20261212.json) | The same denials with a corrected probe. It reports the Internet call as inconclusive, so its verdict is fail | Azure Container Apps job, Japan East |
| [EV-ACCESS-CLOUD, 27 December](./case-study/EV-ACCESS-CLOUD.20261227.json) | All seven forbidden requests were denied again. The Internet call was inconclusive again, so its verdict is fail | Azure Container Apps job, Japan East |
| [EV-EGRESS, 27 December](./case-study/EV-EGRESS.20261227.json) | A control for the Internet call: 0 of 2 addresses connected with the deny rule, 2 of 2 with a temporary allow rule, and 0 of 2 after its removal. One host and TCP 443 only | Azure Container Apps job, Japan East |
| [EV-CLOUD-E2E, first run](./case-study/EV-CLOUD-E2E-FIRST.20261212.json) | An incomplete run was reported Ready, and the wave was approved | Azure, Japan East, one account holding every role |
| [EV-CLOUD-E2E, second run](./case-study/EV-CLOUD-E2E.20261212.json) | After the fix, an incomplete run was reported Unknown, and the approval was refused | Azure, Japan East, one account holding every role |
| [EV-CLOUD-E2E, 25 December](./case-study/EV-CLOUD-E2E.20261225.json) | No run stopped early, and the approval was accepted. In all three runs, the agent ended without its final report | Azure, Japan East, one account holding every role |
| [EV-CLOUD-E2E, 27 December](./case-study/EV-CLOUD-E2E.20261227.json) | A run was incomplete again. It was reported Unknown, and the approval was refused. The verdict is fail, because the script expected every run to finish | Azure, Japan East, one account holding every role |
| [EV-COST, 27 December](./case-study/EV-COST.20261227.json) | The bill for one environment with two fictional banks: USD 17.92 on 25 December and USD 19.89 on 26 December, without labour, support or tax | Azure, Japan East |
| [EV-LOAD, 27 December](./case-study/EV-LOAD.20261227.json) | Reading the status: 95% of answers within 0.91 s for 20 readers at once, and 1.42 s for 80. No error in 21,136 requests | Azure, Japan East, one sending job |
| [EV-MONITOR-CLOUD, 27 December](./case-study/EV-MONITOR-CLOUD.20261227.json) | The monitor found 8 of 8 injected problems without a false alarm, 95% within 917 ms, at 26 of a planned 100 reports a second | Azure SQL, Japan East |
| [EV-ALERTS, 27 December](./case-study/EV-ALERTS.20261227.json) | Three of six alert rules fired. Nobody answered an alert | Azure, Japan East |
| [EV-ISOLATION](./case-study/EV-ISOLATION.json) | One of 3, 5 and 8 participants stopped. The others became ready, and the approval was refused | One local process. It says nothing about capacity |
| [EV-HOLDOUT of 31 December, on Azure](./case-study/EV-HOLDOUT.20261231-azure.json) | The same comparison as a job on Azure, with 40 other new defects and 5 runs each. gpt-6.3-astra: agent 0.52, random choice 0.496, derived tests 0.336. No advantage shown. Refused requests stopped 83 of 200 runs | Azure Container Apps job, Japan East |
| [EV-THROTTLING of 31 December](./case-study/EV-THROTTLING.20261231-azure.json) | Model requests by HTTP status during the measurements on Azure. From about 07:23 to 07:45 UTC, 253 of 340 requests of gpt-6.3-astra were refused | Azure Monitor |
| [EV-ANALYSIS-AZURE](./case-study/EV-ANALYSIS-AZURE.json) | Calculated from the records of 31 December on Azure: intervals for five models, the 22 defects without a refused request, a view chosen after the run (0.882 against 0.822), and time and cost of the rounds with and without AI. It does not change a verdict | local |
| [EV-LOAD of 31 December, on Azure](./case-study/EV-LOAD.20261231-azure.json) | Reading the status: 95% of answers within 0.86 s for 20 readers at once, and 3.31 s for 80. No error in 17,449 requests | Azure, Japan East. One job sent the requests |
| [EV-MONITOR-CLOUD of 31 December, on Azure](./case-study/EV-MONITOR-CLOUD.20261231-azure.json) | The monitor found 8 of 8 injected problems without a false alarm, 95% within 1,054 ms, at 27 of a planned 100 reports a second | Azure SQL, Japan East |

Four notes help when you open the files:

- The November records were captured with the hand-written oracle. The records dated 12 December or later used the oracle built from this toolkit's engine and payments pack.
- The orders and customer API packs have not run on Azure.
- The first three EV-MODEL files also contain a second model. The [white paper, appendix F](../docs/white-paper.md#appendix-f-three-rounds-with-ai-after-a-fixed-list) shows all configurations and explains why the comparison does not rank them.
- The two EV-ORACLE files contain `"environment": "local"`. They also record the name of the Container Apps job and the region.
