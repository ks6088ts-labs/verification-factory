# ADR-E01 Define role boundaries first; decide product additions individually

English | [日本語](./ADR-E01_role-boundaries-before-products.ja.md)

| Item | Value |
| --- | --- |
| Status | Role separation adopted; comprehensive hybrid is a conditional extension |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

The product serves several roles that must be kept apart. Separating roles is not the same as adding products. Three options were compared: putting everything into one product, a minimum configuration with boundaries between roles, and a full stack of several products.

## Decision

Keep four things separate: data and verdicts inside each bank, control information at the centre, the supply chain, and decisions made by people.

The choice of products follows [ADR-001](./ADR-001_minimum-configuration-centered-on-c.md). Fabric, M365, ITSM, AKS and Azure Local are not mandatory.

## Consequences and validation

For each boundary, define the contract, the identities, the data classification, who is responsible and what happens during an outage. Test three failures separately: an outage of the alliance's systems, an outage of the supply chain and a failure at one bank.

Moving complexity into a platform team only hides the operating effort. It does not remove it.

## Reassessment and sources

Reconsider when an unmet requirement and the added benefit can both be measured, and when the incremental cost, operating responsibility and exit conditions can be approved.

Sources: [Comparison](../research/implementation-approach-comparison.md), [PRD](../prd.md).
