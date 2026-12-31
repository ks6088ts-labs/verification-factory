# ADR-A01 Reject centralized details; retain hosted agents as an in-bank alternative

English | [日本語](./ADR-A01_reject-centralized-hosted-agents.ja.md)

| Item | Value |
| --- | --- |
| Status | Centralization rejected; in-bank hosting adopted as an opt-in for A1/A2/A5 by [ADR-I08](./ADR-I08_in-bank-foundry-hosted-agents.md) |
| First issued/revised | 2026-10-27/2026-11-07 |

## Context and options

The product has five agent roles, A1 to A5. The question is who should run them, and where. Three options were compared:

- run all five roles centrally for the alliance;
- run them on a managed service within each bank;
- have each bank host them itself.

Hosted agents, a managed service, are attractive for operations because they isolate sessions and handle identity and state. However, a service located in the country is still not the same as execution within each bank.

## Decision

Reject the centralized configuration. It would collect confidential source code and detailed evidence in one place, which violates the hard gates HG-LOCAL and HG-SHARE. Consent from the member banks is not enough to relax these constraints, because they come from the scenario.

Keep hosted agents inside each bank as a candidate, to be compared with the Container Apps and Jobs used in the MVP.

## Consequences and validation

Weigh the benefits of managed operation against its handling of state, authorization, networking and restoration, and against its session limits and billing.

Separate projects or sessions do not by themselves show that banks are isolated from each other. Three things have to be measured: that A3 (drills) can inject faults only into permitted targets, that A4 (monitoring) is refused production operations, and that Bank-A keeps working when Bank-B stops.

## Reassessment and sources

Hosted agents can be adopted as an in-bank host if the country, the functions and the contracts fit, and if the operating effort saved is worth more than the added cost.

**2026-11-07:** hosted agents are now generally available in Japan East and Japan West. Each agent has its own Entra identity, each session is isolated in a VM, and outbound traffic can go through a VNet. [ADR-I08](./ADR-I08_in-bank-foundry-hosted-agents.md) therefore adopts, as an opt-in, one Foundry project per bank that hosts A1, A2 and A5. The centralized configuration stays rejected, and A3 and A4 stay out of hosted agents.

Sources: [Q01](../research/Q01_azure_agent_platform.md), [ADR-001](./ADR-001_minimum-configuration-centered-on-c.md).
