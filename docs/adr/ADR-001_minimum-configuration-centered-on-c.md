# ADR-001 Recommend a minimum configuration centered on C's principles, not mandatory convergence on E

English | [日本語](./ADR-001_minimum-configuration-centered-on-c.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted; implementation, measurement and customer approval incomplete |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

The scenario covers the whole of APAC. It requires each bank to run the verification in its own environment, to share only anonymized results and to give the system no authority over production. One payment rail in Japan has a deadline, but that is not the deadline of this product.

Five ways of building the product were compared. The letters A–E are used throughout the ADRs.

| Option | Benefit | Why it is not adopted as it stands |
| --- | --- | --- |
| A Centralized managed | Operations are consolidated | Collecting bank details centrally violates the scenario constraints. Using the same products inside each bank remains a candidate |
| B In-bank edge | Each bank can operate independently | It is not confirmed that every bank needs it, can pay for it or can staff it |
| C Managed as code | Changes can be reviewed, reproduced and traced to their origin | CI alone provides neither continuous monitoring nor a screen for decisions |
| D Low-code | Entry points, notifications and records | The suitability, cost and approval of running work externally are not confirmed |
| E Comprehensive hybrid | A specialized platform for each role | It adds integration, authorization, operations and cost, and its benefit is unproven |

## Decision

Build on option C: manage the test kit, the rules and the evaluations as code. Then add only what C lacks. The minimum configuration consists of in-bank Container Apps and Jobs, an independent oracle that decides pass or fail, SQL, Blob storage, suitable in-country models, continuous monitoring and a lightweight UI. The [PRD](../prd.md) defines the scope.

This replaces three earlier claims: “eventual convergence on E”, “fastest because a harness exists” and “Japan passes sovereignty gates”.

A product is added only when all of the following exist: an unmet requirement, a measured improvement, a known incremental cost, someone to operate it and conditions for leaving it.

## Consequences and validation

The project still has to build its own authorization, state handling, revocation and monitoring. A simple configuration is not automatically a safe one.

The design is validated by running every P0 (highest-priority) story end to end, by negative tests, by resuming interrupted runs, by the reference workload B0 defined in the PRD and by a comparison with no AI. Until those are done, no hard gate (HG) and none of the stages G0–G3 counts as passed.

## Reassessment and sources

Remove any AI role that adds no value beyond what CI already provides. If in-country suitability, performance or operations fall short, compare hosted agents, in-bank inference, Durable and duplicated monitoring one at a time.

Sources: [Comparison](../research/implementation-approach-comparison.md), [Validation plan](../validation.md).
