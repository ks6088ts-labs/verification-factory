# ADR-E07 Keep one authoritative decision record, separate from notifications and execution gates

English | [日本語](./ADR-E07_single-decision-authority.ja.md)

| Item | Value |
| --- | --- |
| Status | Authoritative-record separation adopted; ITSM/Pipelines/Teams are conditional extensions |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

Several tools can record or display an approval, so the project has to decide which record counts. Three options were compared: approval in Teams, two authoritative records in an IT service management (ITSM) system and Pipelines, and one authoritative record with gates that check against it.

A convenient notification does not prove that a decision is authentic.

## Decision

Keep one authoritative record. In the MVP it is central SQL, which stores the snapshot, the target version, the person who decided, the result, the reason and the expiry.

If a real ITSM system is adopted, that system becomes the authoritative record. Pipelines then only checks that the subject, the version and the validity match. Teams only sends notifications and links to the record.

## Consequences and validation

The person who requests an approval and the person who gives the final approval must be different. The system rejects agent identities, self-approval, old versions, revoked items and conflicting simultaneous operations.

Administrators can bypass checks. Changes to settings are therefore audited, together with who made them, why, on what subject and until when. A bypass is not an approval by the change board (CAB).

If verification is impossible, communication is lost or the revocation information is too old, the decision is put on hold.

A human decision is not an operation in production, and the product does not call any payment API.

## Reassessment and sources

Reassess when the requirements for a real ITSM system, the authority model, retention, restoration and the handling of exceptions are settled.

Sources: [Pipelines documentation](https://learn.microsoft.com/en-us/azure/devops/pipelines/process/approvals?view=azure-devops), [Q04](../research/Q04_m365_copilot_studio_purview.md), [PRD](../prd.md).
