# Q05 Fabric: a monitoring/analytics candidate to add after measuring need

English | [日本語](./Q05_fabric.ja.md)

**Question:** does the MVP need Microsoft Fabric for monitoring and analytics?

**Conclusion:** not at the start. The MVP begins with a lightweight UI and monitoring by fixed, deterministic rules. Fabric can be added if measurements show that it is needed. An earlier version of this research counted Fabric F64 as a mandatory cost for every option, and that assumption has been removed.

**Status:** as of 2026-11-02. Shared status and limitations: [documentation index](../README.md#terminology-and-limitations).

## Sources and verification scope

Q05-S002 and Q05-S004 were read on 2026-11-02. The others are references to check before adoption.

| ID | Primary source | Status / verified issue |
| --- | --- | --- |
| Q05-S001 | [Regional availability](https://learn.microsoft.com/en-us/fabric/admin/region-availability) | Old research reference. Check individual features, capacity and recovery destinations before adoption |
| Q05-S002 | [Copilot privacy](https://learn.microsoft.com/en-us/fabric/fundamentals/copilot-privacy-security) | 2026-11-02. Copilot is disabled by default outside the US and EU. Using it requires a setting that permits out-of-region processing |
| Q05-S003 | [Copilot tenant settings](https://learn.microsoft.com/en-us/fabric/admin/service-admin-portal-copilot) | Reference for the settings. The values in effect in the adopting tenant are unverified |
| Q05-S004 | [Activator](https://learn.microsoft.com/en-us/fabric/real-time-intelligence/data-activator/activator-introduction) | 2026-11-02. It triggers actions when events meet a condition. The page describes low latency for stateless streaming rules. That is not a service level objective (SLO) for this whole project |
| Q05-S005 | [Outbound access protection](https://learn.microsoft.com/en-us/fabric/security/workspace-outbound-access-protection-overview) | Old research reference. Combinations with sharing, Private Link and similar features are unverified |
| Q05-S009 | [DR](https://learn.microsoft.com/en-us/fabric/security/disaster-recovery-guide) | Old research reference. Check data types, region pairs and restrictions after a restore before adoption |

## Conditional adoption

**Monitoring verdicts come from approved rules.** They must not depend on an LLM.

**A second monitor has to prove its value.** Run both monitors on the same fixed replay. Compare precision, recall, detection time, disagreements and operating effort. Duplication alone does not help when both monitors miss the same input, apply the same wrong rule, or lose the same identity service or region.

**Activator must not reach production payments.** Use it to notify people of anomalies and to bring them into the decision.

**A domestic Fabric capacity is not enough.** It does not show that Copilot or connected services also process data in the country.

**F64 is not a default.** Its need depends on the number of viewers, licensing and processing volume. Compare it with smaller capacities and the existing UI before fixing it.

## Sharing pattern

Data leaves a bank only in this order:

1. Keep the original records inside the bank.
2. Apply an allowlisted schema and granularity, suppress small groups, and restrict queries whose results could be compared to recover individual details.
3. Share only test metrics that are confirmed to be anonymized.

This boundary stays the same whatever the sharing method. External sharing without a copy is still sharing if another tenant can view or process the data. A separate area for sharing, with weaker protection of outbound access, is not safe by itself. Validate the inputs, outputs, permissions and destinations.

## What is still unknown

- The actual region, and the combination of network settings.
- Replication and recovery destinations.
- The latency of rules that include business conditions.
- Whether the benefit justifies the cost.

Fabric must not become mandatory for the MVP until the evidence for US-24 is complete. US-24 is the PRD user story that checks whether duplicated monitoring reduces missed alerts.

Related: [ADR-E05](../adr/ADR-E05_deterministic-cutover-monitoring.md), [validation plan](../validation.md).
