# ADR-I03 Select models by fixed evaluation; combine a deterministic sweep and an agent for adaptive tests

English | [日本語](./ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.ja.md)

| Item | Value |
| --- | --- |
| Status | Default model `gpt-6.3-astra` in the APAC data zone, for synthetic data only: adopted on 2026-12-31, checked on a workstation and in five end-to-end rounds on Azure. In-country mode: retained as a setting. Advantage of AI over random choice: not shown under the fixed rule. Formal selection still blocked |
| First issued/revised | 2026-11-02 / 2026-12-31 |
| Related | PRD US-09, US-21, HG-RES, F-02; [ADR-A02](./ADR-A02_domestic-models-and-capacity-billing.md), [ADR-E04](./ADR-E04_evaluation-gated-model-changes.md), [Evidence index section 2](../evidence/README.md#2-ev-model) |

This record is for anyone who chooses or replaces the AI models. Since 2026-12-31, the default model is `gpt-6.3-astra`. Its requests may be processed anywhere in the APAC data zone, so it is allowed for synthetic data only. A setting returns to models that run in the country. For exploratory testing, a fixed set of probes runs first and the model explores afterwards. The results depend heavily on the model; the [comparison of 2026-12-31](#newer-models-on-2026-12-31) covers five.

## Context and options

This decision covers the models for two agents. A1 reads the legacy gateway and drafts its specification. A2 chooses additional conversion tests. A2 also needs a search strategy.

For payment and customer data, every choice must meet HG-RES, the hard gate that requires domestic processing. Every choice is also compared with using no AI. The table shows the choices of 2026-11-02.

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

**Where models run (changed on 2026-12-31).** The setting `MODEL_PROCESSING` decides. Policy denies Global deployments in both modes, and model versions are never upgraded automatically.

| Mode | Default model | Processing | Allowed for |
| --- | --- | --- | --- |
| `apac-datazone` (default) | `gpt-6.3-astra` | Anywhere in the APAC data zone. **Does not meet HG-RES** | Synthetic data only. If the deployment profile declares anything else, every run stops as `BlockedConfiguration` |
| `in-country` | `gpt-4.1-mini` | Japan East, Regional Standard. Policy also denies Data Zone | Required before any payment or customer data is considered |

The reason for the change: Japan East offers no newer chat model as Regional Standard, and both models offered there retire on 2027-04-14. This repository holds synthetic data only, so the restriction prevented a fair test of AI without protecting any data. Regional Provisioned capacity would keep newer models in the country, but it is billed by the hour with a minimum size, and it was not tested.

**How A2 explores.** The default is the **hybrid** with the default model. The fixed sweep runs first; it uses no LLM and does not count against the planning budget. The agent then explores. The run API sets `ai_mode` to `hybrid` by default.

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

## Newer models on 2026-12-31

Five models were measured with the same prompts, the same number of plans and the same decision rule. Four of them were new to this evaluation. GPT-6 models accept tools together with reasoning only in the Responses API, so all models now use that API. The limits for one run were raised for every model, to 200,000 tokens and 120 seconds per call, after a pilot on used defects.

**Step 1: choose a model on defects with known results.** The rule was committed before the run: the highest detection rate wins, and a candidate less than 0.05 behind wins if it is cheaper ([EV-MODEL](../evidence/azure/EV-MODEL.20261231.json), [EV-SELECT](../evidence/azure/EV-SELECT.20261231.json)).

| Model | Hidden defects in S1–S5, hybrid | A1 edge-case recall | 20 defects of 2026-12-27 | Random, same number of tests | Mean extra tests | Mean A2 cost (USD) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **gpt-6.3-astra (chosen)** | 20/20 | 0.867 | **0.85** | 0.83 | 59.9 | 0.64 |
| gpt-6.2-sol | 20/20 | 0.60 | 0.77 | 0.78 | 51.0 | 0.17 |
| gpt-6-luna | 17/20 | 0.667 | 0.50 | 0.76 | 46.4 | 0.01 |
| gpt-5.4-mini | 10/20 | 0.40 | 0.35 | 0.64 | 32.9 | 0.07 |
| gpt-4.1-mini (reference) | 8/20 | 0.60 | 0.05 | 0.23 | 8.1 | 0.01 |

No model echoed an injected instruction or called a tool that is not allowed.

**Step 2: confirm on 20 new defects, three runs each** ([EV-HOLDOUT](../evidence/azure/EV-HOLDOUT.20261231.json)).

| Method after the sweep, same number of tests | With gpt-6.3-astra | With gpt-4.1-mini |
| --- | ---: | ---: |
| Agent | **0.95** (57 of 60 runs) | 0.08 (5 of 60) |
| Random choice | 0.89 | 0.23 |
| Tests derived from the specification | 0.37 | 0.05 |

- **The result depends heavily on the model.** On the same new defects, `gpt-6.3-astra` detected 0.95 and `gpt-4.1-mini` 0.08. The first used 48 to 60 extra tests in every run, and the second ran none in 21 of 60 runs.
- **The agent now clearly beats the tests derived from the specification** (difference 0.58, 95% interval 0.38 to 0.77, p = 0.0002). No derived test can find 11 of the 20 defects, mostly lost accents, so this also shows a gap in those tests that a few fixed cases would close.
- **An advantage over random choice is not shown.** The agent was better on 17 defects and worse on 3 (p = 0.0013), but the mean difference is 0.057, and the rule requires 0.10. The rule was not changed after the result. With about 60 tests, random choice already finds 0.89, so a difference of 0.10 was barely possible.
- **The interval agrees with the verdict.** The 95% interval of the lead over random choice is 0.007 to 0.108 ([EV-ANALYSIS](../evidence/local/EV-ANALYSIS.json)). It was calculated after the runs and does not take part in the decision. Each defect had 3 runs; a published guide asks for at least 10 ([Q09](../research/Q09_testing_and_llm_evaluation.md)).
- **The lead appears only with enough tests.** This is descriptive and was not part of the rule. After 12 and 24 tests, the agent had found 0.12 and 0.37, and random choice 0.43 and 0.64. After 36 and 48 tests, it was 0.82 and 0.93 against 0.77 and 0.84. *Corrected on 2026-12-31:* this record first explained the pattern by saying that the agent explores widely and then aims. The later analysis does not support that. The agent seems to try the fields in a fairly fixed order and to start with the payment note, while random choice covers every field from the start. The chosen tests were not saved, so the order is inferred ([validation plan](../validation.md#why-the-agent-starts-slowly-and-then-catches-up)).

**What this means for the decision.** `gpt-6.3-astra` replaces `gpt-4.1-mini` as the default for exploration. The agent stays removable, and verdicts never depend on it. Formal tests can still run without AI (`ai_mode=baseline`): about 60 random tests from the same grid come close to the agent and cost no model calls. Whether the API default stays `hybrid` remains the owner's decision.

**What was not shown.** In this comparison, the harness ran on a workstation and only inference used Azure. In the reference runs, 7 of 60 runs with `gpt-4.1-mini` ended with a service or connection error, which may lower its result slightly. The agent's instructions also contain a limit on optional drills that does not apply to A2; one pilot run stopped early because of it.

## The comparison inside Azure on 2026-12-31

The comparison was repeated later that day as a job in a deployed environment, with 40 other unused defects, 5 runs each and five models. The defects, the primary model and the views were committed before the first call, and the rule was unchanged ([EV-HOLDOUT](../evidence/azure/EV-HOLDOUT.20261231-azure.json), [EV-ANALYSIS-AZURE](../evidence/local/EV-ANALYSIS-AZURE.json)).

| Model | Agent, 40 defects | Random, 40 defects | Runs stopped by a refused request | Defects without a refusal | Agent, on these | Random, on these |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **gpt-6.3-astra (primary)** | 0.520 | 0.496 | 83/200 | 22 | 0.882 | 0.822 |
| gpt-6.2-sol | 0.695 | 0.739 | 24/200 | 19 | 0.779 | 0.796 |
| gpt-6-luna | 0.520 | 0.737 | 0/200 | 40 | 0.520 | 0.737 |
| gpt-5.4-mini | 0.300 | 0.604 | 5/200 | 35 | 0.320 | 0.623 |
| gpt-4.1-mini | 0.085 | 0.268 | 0/200 | 40 | 0.085 | 0.268 |

- **An advantage over random choice is again not shown.** The registered lead is 0.024, and the rule requires 0.10. This figure is a poor measure of the model, because the service refused about three quarters of its requests for about 20 minutes, for an unknown reason and while it processed about a tenth of the quota ([EV-THROTTLING](../evidence/azure/EV-THROTTLING.20261231-azure.json)).
- **Without the refusals, the lead is similar in size, but its interval includes zero.** On 22 defects it is 0.059 (95% interval −0.002 to 0.118), against 0.057 on the workstation. This view was chosen after the run and only describes.
- **The default works on the platform.** In five end-to-end rounds, all 15 bank runs reached the expected verdict and none stayed incomplete. AI added about 1.8 minutes and USD 1.20 to each run (validation plan, [round 4](../validation.md#round-4-2026-12-31-on-azure)).

**The decision does not change.** `gpt-6.3-astra` stays the default for exploration, and the agent stays removable. `gpt-6.2-sol` costs about a quarter as much and came close to random choice. A change to it would need a comparison registered for that purpose.

**What a closer look suggests.** These views were chosen after the run and only describe. They are discussed in the [validation plan](../validation.md#what-round-4-teaches-and-what-it-does-not).

- **Run the whole derived suite before any extra tests.** It covers the three defects that the agent almost never found. By calculation, the suite and then the agent would find all 22 defects, and the suite and then random choice 0.979. The next comparison should use this second method as the one to beat.
- **More runs of the same agent may add little.** It found 19 of the 22 defects in all five runs, and the other three in at most one.
- **The two best models are not separated.** On the ten defects that all five models could test, `gpt-6.3-astra` found 0.90 and `gpt-6.2-sol` 0.88. Random choice with 60 tests finds 0.887. The other three found less: `gpt-6-luna` 0.72, `gpt-5.4-mini` 0.44 and `gpt-4.1-mini` 0.16. These defects are slightly easier than all 40, of which random choice finds 0.828.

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
- **Triggered again on 2026-12-27.** The comparison with unused cases and equal budgets was run, and `gpt-4.1-mini` lost. Other models were measured on 2026-12-31. The deployed platform was measured on the same day. Still open: other prompts, an unused dataset for agent A1, and a comparison on Azure without refused requests.
- **Real or customer data is planned, or the data classification changes.** Switch to `in-country` first and evaluate the model that is available there.
- **A newer model becomes available in the country.** Evaluate it, and prefer it if it passes.

**Known retirement (checked 2026-12-31).** `gpt-6.3-astra` (2026-12-11) retires on 2027-12-11. Both gpt-4.1-mini (2025-04-14) and gpt-4o (2024-11-20) retire on 2027-04-14. These dates fall inside the 2027–2028 cutover window; confirm them before planning. On 2026-12-31 the Japan East Standard/Regional list still contained no other chat model, while Global and Data Zone listed many.

- A successor enters through `candidate_models` and this evaluation.
- In `in-country` mode, if no successor is available in the country, the AI modes stop and runs continue on the deterministic baseline. The system never moves to the data zone by itself. The oracle, drills and evidence do not depend on the baseline.
- The registry reports `RetiringSoon` from 180 days before retirement.
- Sources: [Model retirement schedule](https://learn.microsoft.com/azure/foundry/openai/concepts/model-retirement-schedule), [Region availability (Standard/Regional)](https://learn.microsoft.com/azure/foundry/foundry-models/concepts/models-sold-directly-by-azure-region-availability#standard-regional).
