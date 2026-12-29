# ADR-E06 Advance stages on evidence; do not automate product additions

English | [日本語](./ADR-E06_evidence-gated-staged-rollout.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted; replace old G0–G2 definitions with PRD G0–G5 |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

The product has to grow in some order. Three approaches were compared: build everything at once, work steadily towards option E (the comprehensive hybrid in [ADR-001](./ADR-001_minimum-configuration-centered-on-c.md)), or start from a minimum supported by evidence and extend it selectively.

## Decision

Take the third approach. Work moves to the next stage only when the outcomes of the current one have been verified.

| Gate | Outcomes to verify |
| --- | --- |
| G0 | Authoritative specifications, deployment, rules, evaluation sets and the people responsible |
| G1 | Deterministic oracle, kit, simulated twin and negative tests |
| G2 | Every P0 story end to end, five roles, approvals, monitoring and evidence |
| G3 | Reference workload B0, model comparison, independent review, demonstration and assessment of value |
| G4 | Pilot with the actual countries, banks, specifications and operations |
| G5 | Readiness and human decisions for each production wave |

None of these gates has been passed.

Adding a product is a separate change decision, made in response to an unmet requirement. G3, for example, does not require Fabric or similar products.

## Consequences, validation and reassessment

Do not advance while a safety or quality condition is unmet. If the hypothesis that the product reduces effort turns out to be wrong, review the recommendation to invest.

Results from the synthetic MVP do not show that customers would see no impact, or that fallback works at every bank.

Reassess when the assumptions, specifications, responsibilities or measurements change.

Source: [PRD chapter 10](../prd.md).
