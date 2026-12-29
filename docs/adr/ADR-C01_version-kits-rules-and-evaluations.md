# ADR-C01 Version kits, rules and evaluations; separate in-bank execution from central CI

English | [日本語](./ADR-C01_version-kits-rules-and-evaluations.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

The checks have to be reviewable and repeatable, while bank details stay inside the banks. Three options were compared: working by hand only, using CI only, and using a versioned kit together with a runtime inside each bank.

The first version of this record mentioned an existing Python harness. Its existence could not be confirmed, so the design does not assume that it can be extended.

## Decision

GitHub review and CI receive synthetic assets only. Changes to the kit, to the rules and to the evaluation datasets are reviewed separately.

Every bank uses the same kit with its own profile, and an independent oracle judges the results. Bank-specific details and the secret expected answers stay inside the bank.

GitHub Actions is a candidate for CI. Choosing it does not make ARC, AKS or GHE.com mandatory. Monitoring runs as a persistent process, and business approvals are kept in central SQL. A successful CI run is neither an approval by the change board (CAB) nor proof of readiness.

## Consequences and validation

Reproduce the fixed verdicts three times, and keep the differences, failures and versions. The parts that generate tests must be refused access to the answers and must not be able to change the oracle.

Check whether logs or artifacts leak into CI. This check is needed even when the CI runners are located in the country.

## Reassessment and sources

Compare CI products again if the supply chain, the scale of execution or the existing contracts change.

Sources: [Q03](../research/Q03_github.md), [PRD](../prd.md), [ADR-E07](./ADR-E07_single-decision-authority.md).
