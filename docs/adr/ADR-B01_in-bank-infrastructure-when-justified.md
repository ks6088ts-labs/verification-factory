# ADR-B01 Choose in-bank infrastructure when independent operation or similar requirements justify it

English | [日本語](./ADR-B01_in-bank-infrastructure-when-justified.ja.md)

| Item | Value |
| --- | --- |
| Status | Conditional extension |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

Bank data has to stay within each bank. This does not necessarily mean that every bank must install the same hardware. Three options were compared: domestic PaaS for each bank, Azure Local for every bank, and in-bank infrastructure only for banks that are exceptions.

## Decision

Evaluate in-bank infrastructure only for a bank whose requirements domestic PaaS cannot meet. Such requirements concern working while disconnected, who operates the system, who controls the keys, or the facilities.

Neither side is assumed to be right in advance. PaaS in Japan does not always comply, and running on-premises does not automatically give the strongest sovereignty.

## Consequences and validation

In-bank infrastructure brings its own work. Validation has to cover management communications, updates, the trust anchors for signatures, model quality, GPUs, maintenance staff and restoration.

Two results must be confirmed. The same kit and profile must give the same business verdicts as on PaaS, and the system must refuse to operate with an expired permit.

## Reassessment and sources

Reconsider when more banks require in-bank operation, when no suitable PaaS is available, or when existing equipment and operators can be reused. The old total-cost-of-ownership (TCO) estimate is not enough on its own to decide whether procurement is feasible.

Source: [Q02](../research/Q02_sovereign_hybrid.md).
