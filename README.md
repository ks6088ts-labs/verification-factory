# Migration and resilience verification factory

English | [日本語](./README.ja.md)

[![ci](https://github.com/ks6088ts-labs/verification-factory/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ks6088ts-labs/verification-factory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](./LICENSE)

**Find out who is not ready before a shared migration, without collecting their detailed data.**

This repository is a design pattern and a working example for migrations that many organizations must complete together. Each organization runs the same tests in its own environment and shares only a signed summary. AI explores, rules judge and people decide.

![Five banks send a signed summary to a shared gate. Four are ready and one is not, so the gate holds the switch to the new platform.](./docs/images/readiness-cover.svg)

*The idea in one picture: one bank is not ready, so the switch waits. The picture shows five banks; the example in this repository has two. All banks and data are fictional.*

## The problem

In one test, a payment carried a note of 174 characters. After a new gateway had converted it, only 140 characters arrived. The message still had a valid format, so a format check alone would have passed it.

Now imagine a group of banks that share this gateway and must all move to the new one. Deciding whether they may switch is hard for three reasons:

- **One failure affects everyone.** A single bank that is not ready can harm the others.
- **The details must stay inside.** Banks may not hand over their payment messages or detailed test results.
- **Reports can mislead.** Readiness is often judged by dates and pass counts. A pass count can hide a wrong expectation, a missing case or an unfinished run.

**The question is: which participant is not ready, and can we stop the switch without seeing its data?** Banks are only the example. The same question comes up when suppliers move to a new API, or customers to a new version of a service.

## Requirements

A solution has to meet four requirements.

| Requirement | Why | How this repository meets it |
| --- | --- | --- |
| **1. No authority over production** | A test system must not cause the incident that it should prevent | It has no route, credential or button that acts on a production system |
| **2. AI cannot change a verdict** | AI can be wrong, and its answer can vary | A separate rule engine, the **oracle**, judges. Missing, stale or unfinished evidence stays `Unknown` or `Incomplete`, never ready |
| **3. Details stay with the participant** | Detailed data may not leave the organization | Only a signed summary leaves |
| **4. People approve a fixed version** | Someone must answer for the decision | If the evidence changes, people approve again |

The [PRD](./docs/prd.md) has the full requirements and acceptance criteria.

## How it works

1. **Test.** Each bank tests its own gateway build with the same signed test kit. AI agents can suggest where to look, but they are optional.
2. **Judge.** The bank's oracle compares the results with fixed rules.
3. **Share.** After a person at the bank accepts the evidence, the bank sends a signed summary to a central change board.
4. **Decide.** The board approves, holds or rejects the switch.

The example also runs permitted resilience drills and monitors a simulated switch. Fixed rules raise the alerts, and people decide how to respond.

## What you can use

There are three layers, and you can adopt each one separately. They are for migration delivery teams, architects, data engineers, and test or release owners.

| Layer | Take it when | Start here |
| --- | --- | --- |
| **Method** | You want better readiness decisions with your own tools | [Reuse guide](./docs/reuse.md) |
| **verigate** | You need a rule-based judge and generated boundary tests. No cloud or AI needed | [verigate](./accelerator/README.md) |
| **Azure reference implementation** | Participants must stay isolated and still be compared | [Run it locally](#run-it-locally), then [deploy](#deploy-to-azure) |

The [reuse guide](./docs/reuse.md) explains when the asset fits, what to replace, how it was built and what went wrong.

## Results and limits

All results come from synthetic data and fictional banks.

**What worked**

- The oracle found [all 24 planted defects](./docs/evidence/azure/EV-ORACLE.20261231-azure.json) and rejected no correct version. The same author wrote the defects and the rules.
- On Azure, all [7 forbidden requests](./docs/evidence/azure/EV-ACCESS-CLOUD.20261231-azure.json) to the other bank and the shared service were refused.

- With the current default model and without AI, [all 30 bank runs](./docs/validation.md#round-4-2026-12-31-on-azure) of 2026-12-31 on Azure reached the expected verdict.

**What did not work, or has not been shown**

- **The overall verdict is fail.** This applies to all three full Azure validation rounds: 2026-12-12, 2026-12-27 and 2026-12-31. In the last one, a single inconclusive access check is the reason.
- **AI has not beaten random choice by the margin set in advance.** With equal numbers of tests on 20 new defects, the current default model (`gpt-6.3-astra`) [found 95% and random choice 89%](./docs/evidence/azure/EV-HOLDOUT.20261231.json); the rule requires a lead of 10 points. Inside Azure, with 40 other defects and five models, [none showed an advantage](./docs/validation.md#what-round-4-teaches-and-what-it-does-not); refused model requests disturbed that run. On the ten defects that all five could test, [they found between 16% and 90%, and random choice 89%](./docs/validation.md#one-result-for-ai-hides-large-differences-between-models). The result depends heavily on the model. The default is allowed for synthetic data only.
- **Two gaps in the design are open.** After a second approval, the monitor [mistakes the pause before it for missing data](./docs/evidence/azure/EV-WAVE-REPEAT.20261231-azure.json) and stops the switch, which is an error on the safe side. And [a defect found by an extra test does not stop the bank automatically](./docs/validation.md#a-defect-found-by-an-extra-test-does-not-stop-the-bank-automatically).
- **Separation of duties between people is not demonstrated on Azure.** One account held all human roles.
- **The benefit is not measured.** There is no figure for effort savings, and no other team has reused the asset yet.
- **It proves nothing about a real bank.** It does not demonstrate readiness, certification or independent acceptance for a real bank or payment system.

**What it never does:** execute payments or move money, switch a real gateway or roll it back, or inject faults into a production system.

Read the [evidence index](./docs/evidence/README.md) and the [shared limitations](./docs/README.md#terminology-and-limitations) before you use these results.

## Architecture

Each bank has its own portal, worker, oracle and data stores. The federation, which is the shared part, receives signed readiness summaries and permitted aggregate metrics. The oracle decides results independently of the AI agents.

See the [design guide](./docs/design.md) for boundaries, trade-offs and reusable patterns, and the [infrastructure diagrams](./infra/README.md).

## Run it locally

You need Python 3.13, [uv](https://docs.astral.sh/uv/) and GNU Make. An Azure subscription or AI model is not required for `baseline` mode. Initial setup downloads dependencies, the SDK runtime and the official ISO 20022 schemas, so it requires network access.

```bash
make install-deps-dev harness-runtime
make schemas
uv run --frozen factory dev
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000), choose a local user and select `baseline` to run without an AI model. Each run pauses after its first stage (A1, understanding the old gateway) for review by `expert`. An operator can resume it after an approved review and with a valid SimPermit, the permit for a simulated drill.

See the [local users and example screens](./CONTRIBUTING.md#local-portal), [agent harness guide](./docs/agent-harness.md) and [contribution guide](./CONTRIBUTING.md) for more detail.

## Deploy to Azure

Use the [deployment guide](./infra/DEPLOY.md) for prerequisites, settings, deployment and teardown. Azure resources incur charges. Deployment requires Azure and Entra permissions, administrative consent and human accounts for the required roles; the single-user waiver is for demonstrations only.

## Documentation

- [White paper](https://ks6088ts-labs.github.io/verification-factory/): the best next step for new readers. It covers the problem, the gap in existing guidance, the design pattern with its four boundaries, the evidence and its limits, the alternatives, and when to use it. It is built from [site/](./site/).
- [Reuse guide](./docs/reuse.md): apply the asset to another migration.
- [Documentation index](./docs/README.md): requirements, architecture, operations and design decisions.
- [Evidence index](./docs/evidence/README.md): measurements, their conditions and limitations.
- [verigate](./accelerator/README.md): the self-contained verification toolkit, usable without banking services or Azure.
- [Contributing](./CONTRIBUTING.md) · [Security](./SECURITY.md) · [MIT license](./LICENSE)

ISO 20022 schemas are subject to ISO's terms and are not included in this repository.
