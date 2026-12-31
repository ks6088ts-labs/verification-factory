# ADR-A03 Enforce authority and verdicts deterministically; add APIM when needed

English | [日本語](./ADR-A03_deterministic-guardrails-with-optional-apim.ja.md)

| Item | Value |
| --- | --- |
| Status | Control principles adopted; APIM is a conditional extension, now available as opt-in IaC |
| First issued/revised | 2026-10-27/2026-11-06 |

## Context and options

Something has to stop an AI agent from exceeding its authority. Three approaches were compared:

- state the prohibitions only in the prompt;
- rely only on the safety features of a product;
- combine typed APIs with checks on identity, communications and state.

## Decision

Adopt the third approach. The service itself checks every request: the authenticated scope, the permitted tools, the schemas of arguments and outputs, the SimPermit (the permit for a drill), the target version, the budget and the iteration limit. Agents get no write access to the oracle and no production credentials.

Add API Management (APIM) or Content Safety only when a single entry point, rate control or extra inspection is needed.

## Consequences and validation

Agents have no tool that runs arbitrary shell commands or opens arbitrary network connections. Tests must show that the service rejects injected instructions, spoofed identities, XML with external references, changes to the oracle, confidential data in the wrong place and spending beyond the budget.

Two limits remain. Classifiers do not detect 100% of attacks. Passing every negative test does not prove resistance to attacks nobody has thought of.

## Reassessment and sources

Compare gateways when the number of APIs, the number of paths or the load grows. Whether a product is in preview or generally available does not settle the question alone.

Sources: [PRD 14.4](../prd.md), [Q01](../research/Q01_azure_agent_platform.md).

**2026-11-06 reassessment.** A governance review asked for one entry point for all model traffic. The decision stands. A gateway sees model traffic but not tool calls, so the controls inside the process remain the main ones. [ADR-I07](./ADR-I07_opt-in-runtime-policy-as-code.md) covers tool calls.

The gateway is available as opt-in Terraform in `infra/ai_gateway.tf`. Set `AI_GATEWAY=apim` first, then `apim-private` once the private endpoint exists. It works as follows:

- It uses APIM StandardV2, with outbound traffic through a VNet and private inbound access.
- It accepts Entra tokens only from the platform's managed identities, and calls the model with its own identity.
- It limits tokens per client (`llm-token-limit`) and reports token use (`llm-emit-token-metric`). Request and response bodies are not logged.

A separate setting, `DEFENDER_FOR_AI=on`, enables the Defender for AI plan for the whole subscription.

Neither option has been deployed or measured. `terraform validate` and tflint pass. The gateway does not include Content Safety.

Sources for the reassessment: [AI gateway capabilities in APIM](https://learn.microsoft.com/en-us/azure/api-management/genai-gateway-capabilities), [APIM inbound private endpoint](https://learn.microsoft.com/en-us/azure/api-management/private-endpoint), [Defender for AI threat protection](https://learn.microsoft.com/en-us/azure/defender-for-cloud/ai-threat-protection).
