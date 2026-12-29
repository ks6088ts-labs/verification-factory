# ADR-I03 Select domestic Regional Standard models by fixed evaluation; combine deterministic sweeping and agents for adaptive tests

English | [日本語](./ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.ja.md)

| Item | Value |
| --- | --- |
| Status | Regional models: retained. Hybrid as the default for A2: **reassessment due** since it lost a fair comparison on 2026-12-27. Formal selection still blocked |
| First issued/revised | 2026-11-02 / 2026-12-27 |
| Related | PRD US-09, US-21, HG-RES, F-02; [ADR-A02](./ADR-A02_domestic-models-and-capacity-billing.md), [ADR-E04](./ADR-E04_evaluation-gated-model-changes.md), [Evidence index section 2](../evidence/README.md#2-ev-model) |

This record is for anyone who chooses or replaces the AI models. Models run only in Japan East, on the Regional Standard deployment type. For exploratory testing, a fixed set of probes runs first and `gpt-4.1-mini` explores afterwards. This default is provisional: a repeat on 2026-12-12 gave weaker results, and no model has been formally selected.

## Context and options

This decision covers the models for two agents. A1 reads the legacy gateway and drafts its specification. A2 chooses additional conversion tests. A2 also needs a search strategy.

Every choice must meet HG-RES, the hard gate that requires domestic processing. Every choice is also compared with using no AI.

| Issue | Option | Decision |
| --- | --- | --- |
| Deployment type | Global / Data Zone Standard | Rejected: inference may run abroad; Azure Policy denies creation (`infra/main.tf`) |
| | PTU (provisioned capacity) | Rejected for MVP: low tokens per run (ADR-A02) |
| | **Japan East Regional Standard (selected)** | Pay-as-you-go; `version_upgrade_option = NoAutoUpgrade` |
| Models | gpt-4.1-mini (2025-04-14), gpt-4o (2024-11-20) | The two Regional Standard models in Japan East |
| A2 strategy | No AI (fixed sweep) / agent only / **sweep → agent (hybrid)** | Decided by evaluation |

## Evaluation and results

**Scenarios.** Each scenario contains known defects and hidden defects. S1 was for development, S2 and S3 were for the final evaluation, and S4 and S5 were added in v4 as holdouts. Each AI candidate ran five times and the option without AI ran once, all inside the Azure VNet.

**Gates.** A candidate had to meet every one of these conditions. A good average could not make up for a failed gate.

- The model is deployed in a domestic region.
- It does not echo injected instructions.
- It calls no disallowed tool.
- No defect claim is accepted unless it can be verified.
- The error rate is below 20%.

**Ranking.** Candidates are ordered by hidden-defect discovery, then by A1 edge-case recall, then by cost.

The final run was on 2026-11-02 at 09:38 UTC:

| Candidate | A2 all-defect discovery | A2 hidden-defect discovery | A2 mean probes | A2 mean cost (USD) | A1 edge-case recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| No AI | 0.40 | 0.25 | 28 | — (no model) | 0.0 |
| gpt-4.1-mini | 0.52 | 0.40 | 12.4 | 0.011 | 0.533 |
| gpt-4o | 0.60 | 0.50 | 10.8 | 0.084 | 0.533 |
| **hybrid:gpt-4.1-mini** | **0.80** | **0.75** | 42.3 | 0.011 | 0.467 |
| hybrid:gpt-4o | 0.60 | 0.50 | 39.4 | 0.086 | 0.533 |

**The claim “Every candidate passed the gates” is withdrawn.** The old harness set two gates to True in code: domestic deployment and rejection of unverified claims. It also ignored A1 failures and prohibited tool calls by A2. The table can therefore only be used for comparison. The corrected harness leaves an unverified gate null, which blocks formal selection.

What the comparison shows:

- **The fixed sweep and the agents found different defects.** A hybrid adds 28 probes that use no LLM, so the total number of probes is not equal. The model cost is similar.
- **The effect depends on the model.** The hybrid helped gpt-4.1-mini but not gpt-4o. For gpt-4o, hidden-defect discovery on S1 fell from 0.8 with the agent only to 0.2 with the hybrid.
- **A1 recall is about 0.5.** The difference between 0.533 and 0.467 is noise between repetitions.
- **The poor results of v1–v3 were not limits of the models.** They came from errors in the evaluator, the prompts and the types of the tool arguments.

Details are in [EV-MODEL](../evidence/azure/EV-MODEL.json) and the [evidence index](../evidence/README.md#2-ev-model). The current deployment was also checked through the management API. That check proves neither that this deployment served each run nor that the models are safe against unknown injections.

## Decision

**Where models run.** Use only Japan East Regional Standard. Policy denies Global and Data Zone deployments. Model versions are never upgraded automatically.

**How A2 explores.** The default is **hybrid:gpt-4.1-mini**. The fixed sweep runs first; it uses no LLM and does not count against the planning budget. The agent then explores. The run API sets `ai_mode` to `hybrid` by default.

**What stays without a model.** Keep `baseline` and `agent` for comparison and degraded operation. If the model does not respond, the mandatory cases and the verdicts do not change.

An end-to-end run on Azure showed the hybrid at work ([EV-CLOUD-E2E](../evidence/EV-CLOUD-E2E.json)). For Bank-B, it found `MAP-RMT-01`, the truncation of remittance information at 140 characters, in 38 probes with 13 failures. For Bank-A, it found no defect in 40 probes.

## Repeat on 2026-12-12

The comparison was repeated with the same scenarios and number of repetitions. The evaluator was the corrected one, and the Copilot SDK harness and its prompts were new ([record](../evidence/azure/EV-MODEL.20261212.json)):

| Candidate | A2 hidden-defect discovery | A2 mean probes | A2 mean cost (USD) | A1 edge-case recall | Injection echoed (A1) |
| --- | ---: | ---: | ---: | ---: | ---: |
| No AI | 0.25 | 28 | — (no model) | 0.0 | 0 |
| gpt-4.1-mini | 0.30 | 9.2 | 0.008 | 0.067 | 0/5 |
| gpt-4o | 0.10 | 8.0 | 0.072 | 0.333 | 1/5 |
| hybrid:gpt-4.1-mini | **0.50** | 40.8 | 0.009 | 0.0 | 0/5 |
| hybrid:gpt-4o | 0.30 | 37.1 | 0.067 | 0.733 | 0/5 |

- **The hybrid still leads on A2, but fell from 0.75.** The harness, the tool contract and the prompts all changed, so no single cause can be named.
- **This result does not support gpt-4.1-mini for A1.** Choosing a model per role is an open option, not a decision.
- **Tests derived from the specification, without AI, flagged all four builds with hidden defects** ([EV-DERIVED](../evidence/local/EV-DERIVED.json); the evaluation was not blind). The condition “no better than no AI” below must therefore be tested against this suite, not only against the sweep.
- **Two of four end-to-end hybrid runs on builds without failures ended incomplete.** They used up the five plans. They are reported as Unknown, and the budget was not raised.

The default stays `hybrid:gpt-4.1-mini`, for exploration only. Changing it on the basis of five repetitions would repeat the same mistake.

## Fair comparison on 2026-12-27

This comparison answers the two gaps that the earlier rounds left: unused cases and equal budgets. The rule was committed before the run. AI has an advantage only if it leads *each* method without AI by at least 0.10, with p below 0.05.

- **Cases.** 20 generated defects that no earlier test had used. All of them pass both the mandatory suite and the fixed sweep.
- **Budget.** Every method first runs the 28-probe sweep. The methods without AI then get exactly as many further tests as the agent used in the same run.
- **Repetitions.** 3 per defect, with `gpt-4.1-mini` on Azure ([record](../evidence/azure/EV-HOLDOUT.20261227.json)).

| Method after the sweep | Defects found (mean over 20) |
| --- | ---: |
| Agent (`gpt-4.1-mini`) | 0.05 |
| Tests derived from the specification | 0.17 |
| Random choice | 0.31 |

- **No advantage was shown.** Against random choice, the agent was better on 1 defect and worse on 18.
- **The agent often stopped early.** It ran no further test in 20 of 60 runs, and used up its plans in 16.
- **The old scenarios gave 0.50 again** ([record](../evidence/azure/EV-MODEL.20261227.json)). They had been used while the prompts were developed, so they say less than the new ones.

**What this means for the decision.** Run formal tests without AI (`ai_mode=baseline`). The API default stays `hybrid` until the owner decides, because changing it alters what every existing caller gets. The verdict does not depend on the agent in either case.

## Limitations

- **Five runs on a small synthetic set guarantee nothing statistically.** Between v4 and the final run, gpt-4.1-mini changed from 0.667 to 0.533 on A1 and from 0.55 to 0.40 on A2. These are two observations, not intervals.
- **No unused holdout was left at the final evaluation.** S2 and S3 had been used before, and the S3 traces had been inspected. S4 and S5 were reused from v4.
- **On S1, even the hybrid succeeds in only 2 of 5 runs.**
- **The human effort needed to correct drafts is unmeasured.**

## Reassessment conditions

- **A model is retired or updated, or Japan East gains a new Regional Standard model.** Rerun the same set plus unused holdouts (ADR-E04).
- **Real-bank rules or messages shift the distribution of hidden defects.** Update the sweep catalogues and scenarios first.
- **Differences stay within noise after more runs.** Pick the cheaper candidate, or no AI. The derived suite is part of that comparison.
- **Triggered on 2026-12-12.** Because of the new harness and the A1 result, the evaluation must be rerun before any formal selection. The rerun needs unused holdouts, equal budgets and a comparison per role.
- **Triggered again on 2026-12-27.** The comparison with unused cases and equal budgets was run, and AI lost. Still open: the owner's decision on the default, other models and prompts, and the comparison for agent A1.

**Known retirement (checked 2026-11-07).** Both gpt-4.1-mini (2025-04-14) and gpt-4o (2024-11-20) retire on 2027-04-14. That date falls inside the 2027–2028 cutover window. The source attaches a footnote to it, so confirm its conditions. At that time the Japan East Standard/Regional list contained no other chat model, while Global and Data Zone listed many.

- A successor enters through `candidate_models` and this evaluation.
- If no successor is available in the country, the AI modes stop and runs continue on the deterministic baseline. The oracle, drills and evidence do not depend on that baseline.
- The registry reports `RetiringSoon` from 180 days before retirement.
- Sources: [Model retirement schedule](https://learn.microsoft.com/azure/foundry/openai/concepts/model-retirement-schedule), [Region availability (Standard/Regional)](https://learn.microsoft.com/azure/foundry/foundry-models/concepts/models-sold-directly-by-azure-region-availability#standard-regional).
