# ADR-D02 Use Teams for notifications and entry points, not another approval authority

English | [日本語](./ADR-D02_teams-for-notifications-not-approval.ja.md)

| Item | Value |
| --- | --- |
| Status | Conditional extension |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

Teams is a convenient place to tell people that a decision is waiting. If decisions are also stored there, it can become unclear which one is valid, because there are several stores and several places where notifications arrive.

Three options were compared: Teams Approvals as the authoritative record, notifications that lead to an authoritative record held elsewhere, and a standalone Web UI only.

## Decision

The MVP uses a Web UI and keeps the authoritative record in central SQL. If Teams is added, it may carry only authorized information and a link to that record. Responding to a card in Teams does not by itself complete an approval.

## Consequences and validation

Test old notifications, revoked links, notifications that never arrive, two people acting at the same time and access to another bank's items. The target version, the person deciding, the deadline and the reason are all validated against the authoritative record.

Checks in Pipelines have a limit too. An administrator can disable or bypass them, so they are not irrevocable.

## Reassessment and sources

Reconsider when it is confirmed that Teams improves the users' work and that the conditions for storage, restoration and auditing are met.

Sources: [Q04](../research/Q04_m365_copilot_studio_purview.md), [ADR-E07](./ADR-E07_single-decision-authority.md).
