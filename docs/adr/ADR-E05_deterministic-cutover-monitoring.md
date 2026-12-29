# ADR-E05 Use deterministic monitoring as the baseline; add duplication after measuring improvement

English | [日本語](./ADR-E05_deterministic-cutover-monitoring.ja.md)

| Item | Value |
| --- | --- |
| Status | Single deterministic monitor adopted; Fabric duplication is a conditional extension |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

During a cutover, something has to watch for problems and raise alerts. Three options were compared: a custom engine with fixed rules, Activator (part of Microsoft Fabric) alone, and evaluation by two systems in parallel.

A second system does not solve every problem. If both receive the same wrong input or use the same wrong rule, both are wrong. Missing observations and operator mistakes also remain.

## Decision

The MVP has one monitor with fixed rules. It runs continuously and independently of the LLM, detects missing data and stores alerts durably.

Whether to add Fabric is decided in user story US-24 of the PRD. That story checks how often the two systems disagree, the delay, whether fewer problems are missed and the operating cost.

## Consequences and validation

Replay a fixed set of events and measure true positives, false positives and false negatives (TP/FP/FN), precision and detection time. Any comparison must use the same rules, observation windows and freshness limits from the PRD, and the two implementations must be independent so that they can check each other.

A failure of the LLM must not delay an alert. Neither monitor performs any operation in production.

## Reassessment and sources

Reassess if measurements confirm that a single monitor does not meet the requirements. Product descriptions of Activator's low latency do not replace a measurement against this project's nonfunctional requirements (NFRs).

Sources: [Q05](../research/Q05_fabric.md), [Q06](../research/Q06_resilience_ops_observability.md).
