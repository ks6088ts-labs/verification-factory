# ADR-E03 Check processing boundaries per SaaS feature; do not release confidential data without review

English | [日本語](./ADR-E03_saas-copilot-processing-boundaries.ja.md)

| Item | Value |
| --- | --- |
| Status | Usage boundaries adopted; adding SaaS is optional |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

A SaaS product may store code or tenant data in one region and process it with AI in another. Knowing the storage region is therefore not enough. Three options were compared: a blanket prohibition, unrestricted use, and use limited to authorized purposes and information.

## Decision

SaaS that has not been reviewed must not receive payment or customer data, confidential source code, bank-specific settings or detailed evidence. Help that uses only public information or authorized synthetic assets is permitted case by case.

Azure Policy alone cannot control the settings of every SaaS product, so it is not treated as sufficient.

## Consequences and validation

List every path that information can take: the clients, planners, models and tools in use, and the paths for recording and support.

Labels, data loss prevention (DLP) and secret detection are supporting measures. The controls to validate are the schema that lists what may be shared, and the separation of access.

Do not claim that avoiding SaaS lowers productivity unless it has been measured.

## Reassessment and sources

Reassess when the regions offered, the contracts or the features change. The addition of in-country inference does not automatically permit use with confidential data.

Sources: [Q03](../research/Q03_github.md), [Q04](../research/Q04_m365_copilot_studio_purview.md), [Q05](../research/Q05_fabric.md).
