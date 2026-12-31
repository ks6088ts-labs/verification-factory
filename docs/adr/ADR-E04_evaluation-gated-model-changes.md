# ADR-E04 Review model, prompt and tool changes through fixed evaluations

English | [日本語](./ADR-E04_evaluation-gated-model-changes.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted |
| First issued/revised | 2026-10-27/2026-12-31 |

## Context and options

Models are retired and replaced, and a new model, prompt or tool can change how an agent behaves. Three ways of handling this were compared: replace as needed without review, select by name or average score, and manage changes with fixed datasets and safety gates.

The date on which a model retires must be checked in the official information for the version actually deployed.

## Decision

Adopt fixed datasets and safety gates. Pin the versions of models, prompts, tools, evaluation sets and configuration, and compare every candidate with no AI. Keep the expected answers isolated from the components that generate output.

A change to the oracle is approved separately from a change to a model.

## Consequences and validation

The oracle decides pass or fail, but an unchanged oracle does not mean unchanged results. The inputs and tests an agent selects, its explanations, its completion rate and its use of tools can all change. The evaluation must therefore look at more than how varied the explanations are.

Run each evaluation five times. Record critical defects, leakage, grounding, additional verification, cost, latency and reasons for stopping. A good average cannot make up for a safety failure.

## Reassessment and sources

Reassess when a model is retired or becomes unavailable, when quality falls or when the in-country conditions change. If there is no successor, stop or reduce the scope. Do not fall back automatically to a model abroad.

**2026-11-07:** both approved deployments retire on 2027-04-14, and no successor chat model was listed for Standard/Regional in Japan East ([ADR-I03](./ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.md#reassessment-conditions)). `MODEL_LIFECYCLE` in the registry holds this information, and it is shown in `/api/governance` and `factory governance export`. A deployment that is not listed there is shown as `Unknown`, never as `Supported`.

**2026-12-31:** the default model changed to `gpt-6.3-astra` after a comparison with fixed rules ([ADR-I03](./ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.md#newer-models-on-2026-12-31)). It runs in the APAC data zone and is allowed for synthetic data only. This was a decision by the owner, not an automatic fallback: `in-country` mode still stops when no domestic model is available. The record also states which gate the model does not pass, in-country processing.

Sources: [Validation plan](../validation.md), [Q01](../research/Q01_azure_agent_platform.md).
