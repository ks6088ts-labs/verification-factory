# Q06 Resilience, monitoring and recovery validation

English | [日本語](./Q06_resilience_ops_observability.ja.md)

**Question:** when something fails, what must continue, what must stop and what must remain as evidence? Which tools can test this?

**Conclusion:** the expected behavior comes first, and the tools follow from it. The MVP tests business boundaries with faults that can be switched on in the synthetic twin (a simulated payment system). Chaos and load tools are compared only when faults in the infrastructure have to be tested.

**Status:** as of 2026-11-02. When this note was written, nothing had been measured. Later results are in the [evidence index](../evidence/README.md). Shared status and limitations: [documentation index](../README.md#terminology-and-limitations).

## Sources and verification scope

Only the Pipelines source was rechecked. The requirements in the next section come from the [past cases](payment-rail-cases.md).

| ID | Primary source | Verification scope |
| --- | --- | --- |
| Q06-S001 | [Chaos Studio regions](https://learn.microsoft.com/en-us/azure/chaos-studio/chaos-studio-region-availability) | Old research reference, not retrieved again. Check fault types, APIs and availability at implementation |
| Q06-S002 | [Retail Prices API](https://prices.azure.com/api/retail/prices) | Old prices used in Q08. Individual meters not retrieved again |
| Q06-V01 | [Failure mode analysis](https://learn.microsoft.com/en-us/azure/well-architected/reliability/failure-mode-analysis) | Reference for design reviews. It is not a measurement of any product |
| Q06-V02 | [Pipelines checks](https://learn.microsoft.com/en-us/azure/devops/pipelines/process/approvals?view=azure-devops) | Rechecked 2026-11-02: checks can be disabled, and administrators can bypass them. Compare with the authoritative record and audit exceptions |

## Requirements from public cases

The Zengin and ECB cases show that redundancy is not enough. A test must also cover causes shared by both sides and the capacity of the fallback. Published reference targets, such as the international principles for financial market infrastructures (PFMI), do not automatically become service level objectives for every member bank or for the MVP.

The `EV-` names below identify the evidence that has to show each behavior.

| Event | Expected behavior | Evidence |
| --- | --- | --- |
| One side, both sides or a shared component fails | Drill within the permit. Check consistency, backlog and fallback capacity | EV-DRILL |
| The LLM is unavailable | Deterministic alerts continue. The screen shows that no text was generated | EV-MONITOR |
| Observations are missing, late or suppressed | Show `Unknown` or `Hold`. Never present the last normal value as current | EV-MONITOR |
| The centre is unavailable | Only in-bank validation under a valid permit continues. New approvals stop | EV-RECOVERY |
| Saving or notifying fails | Do not report success. Record durably that the item is unsaved or undelivered | EV-EVIDENCE, EV-MONITOR |
| Data is restored | Check that SQL, artifacts, keys and approvals are consistent | EV-RECOVERY |

## Tool selection

The synthetic twin's fault settings cover the business boundaries in the MVP. Other tools are candidates for other kinds of fault:

- Chaos Studio for infrastructure faults, if they need to be tested.
- Chaos Mesh in a Kubernetes environment.
- A suitable load-testing platform for load.

For each, check the actual target types, regions, permissions and limits. Two controls limit the scope of a drill: the drill permit (SimPermit), and the absence of production credentials.

Do not choose a tool because of a GA date, a retirement date or a “most mature” ranking that only the lost earlier notes support.

## What is still unknown

- Which faults, APIs and regions Chaos Studio supports at the time of implementation.
- Current prices of the individual meters.

The values of the nonfunctional requirements, and the points from which they are measured, are set in the [PRD](../prd.md) and the [validation plan](../validation.md).
