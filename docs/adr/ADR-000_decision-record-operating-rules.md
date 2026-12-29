# ADR-000 Decision-record operating rules

English | [日本語](./ADR-000_decision-record-operating-rules.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted (documentation operating rules) |
| First issued/revised | 2026-10-27/2026-11-24 |
| Authoritative sources | [PRD](../prd.md), [Selection](./ADR-001_minimum-configuration-centered-on-c.md) |

This record is for anyone who reads or writes an architecture decision record (ADR) in this project. It explains how much weight a decision carries, what each status means and what every ADR must contain.

## Meaning of a decision

An ADR records a design decision made by the proposer. It does not show that a real bank, the change board (CAB) or a regulator has approved anything, or that the design has been implemented. Older versions used the label “approved”. That label is no longer used, because no record shows that a customer gave approval.

ADR numbers stay the same so that existing references keep working. Both languages share one filename in English ASCII, `ADR-<ID>_<kebab-slug>`. If the slug in a filename and the text disagree, the current decision in the text is the valid one.

| Status | Meaning |
| --- | --- |
| Design adopted | The current PRD adopts this principle. Implementation and suitability are checked separately |
| Conditional extension | Considered only when the stated requirements, measurements and cost conditions hold |
| Alternative | Not selected now. The comparison and the reassessment conditions are kept |
| Rejected | This configuration conflicts with the constraints of the current scenario. The product itself is not rejected |

## What each ADR records

1. Status, dates of first issue and revision, and related criteria.
2. Context and options: what was compared, with facts kept apart from hypotheses.
3. Decision: what is adopted, what is left out and what changed from earlier decisions.
4. Consequences and validation: benefits, burdens, ways it can fail and the evidence that would confirm a pass.
5. Reassessment and sources: the conditions that would reverse the decision, with the existing notes and primary sources.

Two sets of criteria appear throughout the ADRs, and they do different jobs. The hard gates HG-RES, HG-LOCAL, HG-SHARE, HG-AUTH and HG-SOV ([definitions](../prd.md#142-infrastructure--cloud)) decide whether an option can be selected at all. A high weighted score cannot make up for failing one of them. The gates G0–G5 are stages of adoption. Passing one of these stages does not automatically approve adding a product.

Older texts refer to earlier records named ADR-01 to ADR-14 and to R and N notes. The supplied materials do not contain them, so a reference alone is no reason to carry a decision forward. Use the verification scope in the [research notes](../research/README.md) and the [validation plan](../validation.md) instead.
