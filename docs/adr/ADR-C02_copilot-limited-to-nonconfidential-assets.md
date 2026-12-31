# ADR-C02 Give development Copilot only authorized nonconfidential assets

English | [日本語](./ADR-C02_copilot-limited-to-nonconfidential-assets.ja.md)

| Item | Value |
| --- | --- |
| Status | Usage boundaries adopted; use itself is optional |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

Developers may want help from GitHub Copilot, but whatever they give it may be processed elsewhere. The place where GitHub stores code and the place where Copilot runs inference are different. Three options were compared: no use, unrestricted use, and use limited to authorized assets that are synthetic or not confidential.

## Decision

Choose the third option. Help with development is kept separate from the agents that are part of the product. Copilot may receive only synthetic assets and nonconfidential code that the user is authorized to use.

Nobody has measured how much productivity is lost without Copilot, or how that affects the scenario's goal of a 70% reduction in effort. No claim is made about either.

## Consequences and validation

Separate access by repository, by identity and by device. For each client and feature, check whether it supports the required policies.

Push protection alone cannot fully prevent names, account details or source code from leaking. Inspect prompts, tools, logs, artifacts and exception paths for confidential content.

## Reassessment and sources

If processing inside the country becomes available, that alone does not widen the permitted use. First recheck storage, auxiliary features, contracts and data classification.

Sources: [Q03](../research/Q03_github.md), [ADR-E03](./ADR-E03_saas-copilot-processing-boundaries.md).
