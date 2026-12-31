# ADR-A02 Evaluate models meeting domestic conditions; select capacity billing separately

English | [日本語](./ADR-A02_domestic-models-and-capacity-billing.ja.md)

| Item | Value |
| --- | --- |
| Status | Domestic conditions and comparison principles adopted for payment and customer data; synthetic data may use the APAC data zone since 2026-12-31 |
| First issued/revised | 2026-10-27/2026-12-31 |

## Context and options

Data must be processed inside the country, and Azure offers models under several arrangements that differ in where the processing happens. Four were compared: Global, Data Zone, processing within a geography, and inference inside the bank. Standard and Regional Provisioned deployments also need a check that processing stays within the national border.

Provisioned capacity (PTU) is a separate question. It concerns how capacity is reserved and billed, and says nothing about the quality of a model.

## Decision

Compare three candidates on a fixed dataset: no AI, and two models that meet the in-country conditions. Check where evaluation, state, logs and safety features run, as well as inference. A low price never justifies choosing a candidate that fails the location condition.

Three assumptions from the first version are dropped: the fixed assignment of a small model and of PTU for GPT models, retirement dates that had not been verified, and the claim that “a small model suffices”. The model, its version, the SKU, the unit price and the minimum capacity are fixed at stage G0.

**Exception for synthetic data (2026-12-31).** The reference implementation holds synthetic data only, and no newer model is offered as Regional Standard in Japan East. Its default therefore uses Data Zone Standard, which may process a request anywhere in the APAC data zone ([ADR-I03](./ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.md#decision)). The exception does not meet HG-RES and ends as soon as the data is no longer synthetic. The setting `MODEL_PROCESSING=in-country` restores the domestic condition.

## Consequences and validation

Latency, cost and failure rate are compared only among candidates that have passed the safety and quality thresholds. Keep the results of all five repetitions, including examples of failures. The system never falls back automatically to a model abroad.

Compare PTU with pay-as-you-go billing using the actual load, utilization, minimum purchase unit and billing period.

## Reassessment and sources

Reconsider when a model is retired, or when the countries it is offered in, the capacity, the quality or the amount of use changes.

Sources: [Q01](../research/Q01_azure_agent_platform.md), [Model changes](./ADR-E04_evaluation-gated-model-changes.md).
