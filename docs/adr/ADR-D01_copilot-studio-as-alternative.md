# ADR-D01 Retain Copilot Studio as an alternative requiring feature-specific suitability checks

English | [日本語](./ADR-D01_copilot-studio-as-alternative.ja.md)

| Item | Value |
| --- | --- |
| Status | Alternative; rejected as the MVP core |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

The question is whether the product should be built on a low-code platform. Three options were compared:

- low-code at the centre, with a separate platform for verification;
- low-code for notifications and inquiries only;
- a minimal UI built code-first.

Low-code does not make the task impossible. Heavy work such as large-scale testing can be delegated to external APIs.

## Decision

Build the MVP code-first. With Copilot Studio, several points would first have to be verified. One is whether its planner, connected models, connectors, storage and auditing meet the in-country conditions. The others are version pinning, revocation and separation of duties. An environment located in Japan does not by itself show that generative AI is processed in Japan.

## Consequences and validation

Low-code makes it easy to build entry points for users. A fair comparison must also include the cost, operation and permissions of the external execution platform.

If Copilot Studio is adopted later, test it against the same P0 (highest-priority) acceptance conditions. Not adopting it now does not remove the need for those conditions.

## Reassessment and sources

Reconsider when the processing locations and contracts of the individual features fit, and when improvements in user experience and operations can be measured. A planned year of availability is not enough to schedule a reassessment.

Source: [Q04](../research/Q04_m365_copilot_studio_purview.md).
