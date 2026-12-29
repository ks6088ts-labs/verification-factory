# Migration and resilience verification factory

English | [日本語](./README.ja.md)

[![ci](https://github.com/ks6088ts-labs/verification-factory/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ks6088ts-labs/verification-factory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](./LICENSE)

**Decide whether a migration shared by many participants is ready to proceed, on evidence instead of dates.** AI explores, rules judge and people decide.

**New here?** The [interactive guide](https://ks6088ts-labs.github.io/verification-factory/) explains the problem, the design, the results and the development process to software engineers, with simulators that run in the browser. It is built from [site/](./site/).

## Asset description

This asset helps teams decide whether a migration that many participants must complete together is ready to proceed. Readiness is often judged by dates and pass counts, but a pass count can hide a wrong expectation, a missing case or an unfinished run. With this asset, every participant runs the same tests in its own environment, fixed rules judge the results, only a signed summary is shared, and people approve each step. AI agents can suggest where to look, but they never decide a result.

It has three layers that you can adopt separately:

| Layer | Take it when | Start here |
| --- | --- | --- |
| **Method** | You want better readiness decisions with your own tools | [Reuse guide](./docs/reuse.md) |
| **verigate** | You need a rule-based judge and generated boundary tests. No cloud or AI needed | [verigate](./accelerator/README.md) |
| **Azure reference implementation** | Participants must stay isolated and still be compared | [Run it locally](#run-it-locally), then [deploy](#deploy-to-azure) |

## Purpose and value

**Value.** Find the participant that is not ready before the cutover, compare participants without collecting their detailed data, and give approvers evidence that they can check. Teams start from working code, recorded decisions and known failures instead of a blank page.

**Audience**

| You are | Use it to |
| --- | --- |
| A migration delivery team | Agree on pass lines and approval rules, and compare participants in the same way |
| A cloud solution architect | Reuse the requirements, patterns and Terraform, with the rejected options and their reasons |
| A data engineer | Check record-level conversions to XML or JSON for lost or changed values. It does not reconcile whole tables |
| A test or release owner | Find out why a pass count misleads, and make sure that an unfinished run cannot be approved |

**Limits.** All results come from synthetic data. Effort savings have not been measured, and no other team has reused it yet.

## The problem and the requirements

Readiness is judged by dates and reports, not by evidence that someone else can check. The design answers this with four requirements:

1. **No authority over production.** It has no route, credential or button that acts on a production system.
2. **AI cannot change a verdict.** A separate rule engine, the **oracle**, judges. Missing, stale or unfinished evidence stays `Unknown` or `Incomplete`, never ready.
3. **Details stay with the participant.** Only a signed summary leaves.
4. **People approve a fixed version.** If the evidence changes, they approve again.

The [reuse guide](./docs/reuse.md) explains when the asset fits, what to replace, how it was built and what went wrong.

## The example: banks that share a payment gateway

The reference implementation applies the method to a fictional alliance of banks that replaces a shared payment gateway. Each bank tests its own gateway build with a shared signed kit. It sends a signed summary to a central change board, which approves, holds or rejects the switch. The implementation also runs permitted resilience drills and monitors a simulated cutover. Fixed rules raise alerts, and people decide how to respond.

All data and banks are fictional. The implementation checks and records readiness; it does not move money or operate a production payment system.

## What it does not do

- Execute payments, switch a real gateway, roll it back or inject faults into a production system.
- Demonstrate readiness, certification or independent acceptance for a real bank or payment system.
- Establish that AI-assisted testing is better than testing without AI. In a comparison with equal numbers of tests, the AI agent did [worse than random choice](./docs/evidence/azure/EV-HOLDOUT.20261227.json).

The 2026-12-12 and 2026-12-27 Azure validation rounds both had an overall verdict of **fail**. They used one account for all human roles, so separation of duties between people has not been demonstrated on Azure. See the [evidence index](./docs/evidence/README.md) and [shared limitations](./docs/README.md#terminology-and-limitations) before interpreting the results.

## Architecture

Each bank has its own portal, worker, oracle and data stores. The federation receives signed readiness summaries and permitted aggregate metrics. The oracle decides results independently of the AI agents.

See the [design guide](./docs/design.md) for boundaries, trade-offs and reusable patterns, and the [infrastructure diagrams](./infra/README.md).

## Run it locally

You need Python 3.13, [uv](https://docs.astral.sh/uv/) and GNU Make. An Azure subscription or AI model is not required for `baseline` mode. Initial setup downloads dependencies, the SDK runtime and the official ISO 20022 schemas, so it requires network access.

```bash
make install-deps-dev harness-runtime
make schemas
uv run --frozen factory dev
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000), choose a local user and select `baseline` to run without an AI model. Each run pauses after A1 for review by `expert`; an operator can resume it after an approved review and a valid SimPermit.

See the [local users and example screens](./CONTRIBUTING.md#local-portal), [agent harness guide](./docs/agent-harness.md) and [contribution guide](./CONTRIBUTING.md) for more detail.

## Deploy to Azure

Use the [deployment guide](./infra/DEPLOY.md) for prerequisites, settings, deployment and teardown. Azure resources incur charges. Deployment requires Azure and Entra permissions, administrative consent and human accounts for the required roles; the single-user waiver is for demonstrations only.

## Documentation

- [Reuse guide](./docs/reuse.md): apply the asset to another migration.
- [Documentation index](./docs/README.md): requirements, architecture, operations and design decisions.
- [Evidence index](./docs/evidence/README.md): measurements, their conditions and limitations.
- [verigate](./accelerator/README.md): the self-contained verification toolkit, usable without banking services or Azure.
- [Contributing](./CONTRIBUTING.md) · [Security](./SECURITY.md) · [MIT license](./LICENSE)

ISO 20022 schemas are subject to ISO's terms and are not included in this repository.
