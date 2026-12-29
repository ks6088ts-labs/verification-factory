# ADR-B03 Select in-bank inference by supported configuration and evaluation, not automatic replacement at GA

English | [日本語](./ADR-B03_in-bank-inference-by-suitability.ja.md)

| Item | Value |
| --- | --- |
| Status | Conditional extension; specific stack unselected |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

Some banks may need to run AI models on their own infrastructure. Three options were compared: hosting a model themselves with a tool such as KAITO, Foundry Local on Azure Local, and domestic PaaS that meets the conditions. If a bank forbids sending data outside, PaaS is excluded as well.

## Decision

Withdraw the earlier decision, which made KAITO the default and would have replaced it automatically with Foundry Local once that product became generally available (GA).

Choose a stack only after checking the model's terms of use, the supported hardware, GPUs, Kubernetes, management communications, support and quality.

## Consequences and validation

Compare quality, latency and cost on the same evaluation datasets that are used for A1 (understanding) and A2 (conversion tests). Check tool calls, state and exceptions too, because an OpenAI-compatible API does not guarantee equivalent behaviour.

In the sources checked for this record, Foundry Local on Azure Local is still in preview. Its use in production is therefore not settled.

## Reassessment and sources

Reassess when availability, supported hardware, domestic models or the requirements for in-bank operation change.

Sources: [Q02](../research/Q02_sovereign_hybrid.md), [Model evaluation](./ADR-A02_domestic-models-and-capacity-billing.md).
