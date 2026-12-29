# Q01 Azure agent platforms: distinguish features from suitability

English | [日本語](./Q01_azure_agent_platform.ja.md)

**Question:** where should the AI agents run on Azure, and what does a product's availability tell us about its fit for this project?

**Conclusion:** the proposed MVP runs its own agent code on Container Apps and Jobs. Hosted agents remain an alternative, provided they run inside each bank's boundary. General availability (GA), a region listing or a published price does not show that a service works in this project or suits it. Processing location, storage, authorization and model quality each need their own check.

**Status:** as of 2026-11-02. What was checked is limited to the sources below. An earlier note, R05, has been lost, and nothing here relies on it. Shared status and limitations: [documentation index](../README.md#terminology-and-limitations).

## Sources and verification scope

The first four sources were read on 2026-11-02. The last two are price references kept from the old cost calculation, and their meters were not retrieved again this time.

| ID | Primary source / verification date | Verified issue |
| --- | --- | --- |
| Q01-S001 | [Agent Service limits and regions](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/limits-quotas-regions), 2026-11-02 | Agent Service is GA, and some of its features are still in preview. The Agents column says Yes for Japan East and Japan West. Conditions for individual models and features are separate |
| Q01-V01 | [Hosted agents](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agents), 2026-11-02 | The platform manages containers, identities, session isolation and state. How connected services handle data, and the user's responsibility to verify it, remain |
| Q01-V02 | [Deployment types](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/deployment-types), 2026-11-02 | Standard and Regional Provisioned process data within the specified geography. Global and Data Zone have different processing boundaries |
| Q01-V03 | [Data privacy](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/openai/data-privacy), 2026-11-02 | Prompts, uploads and storage by stateful APIs are treated separately. A promise not to train the provider's models on the data does not prove domestic processing |
| Q01-S002 | Foundry Agents meters in the Azure Retail Prices API | Old price reference, used as input to [Q08](./Q08_pricing_cost_inputs.md). Meters not retrieved again |
| Q01-S003 | Azure OpenAI and Content Safety meters in the same API | Old price reference, used as input to Q08. Meters not retrieved again |

A published price does not show that the service can be procured in the required region and SKU.

## Design application

**Recommended MVP and alternative.** When this note was written, the [PRD](../prd.md) proposed Agent Framework code on Container Apps and Jobs. SDK compatibility and specific versions had not been verified. The PRD has since replaced Agent Framework with the Copilot SDK ([ADR-I10](../adr/ADR-I10_shared-copilot-sdk-harness.md)). The alternative is to use hosted agents within each bank's boundary. Whether to centralize and whether to use a managed service are separate decisions.

Whichever host is chosen, four points need separate attention:

- **Isolation.** Session isolation within one service does not guarantee per-bank authorization, per-bank storage or where the model processes data.
- **Approvals.** Storing state is not enough for business approvals. Their consistency, revocation, idempotency and audit must be designed separately.
- **Location.** Check whether the Azure geography matches the legal border. Include evaluators, safety features, logs and backups in the check.
- **Quality.** Regional PTU is a way to buy capacity and pay for it. It does not mean a high-quality model. Judge quality by model version and evaluation results.

**How to compare models.** Compare a version without AI and two suitable model candidates on the same test set. Compare latency and cost only for candidates that have passed the safety and quality hard gates in the [validation plan](../validation.md). If the gates are not passed, record the comparison as incomplete.

## What is still unknown

The following must be fixed under F-02 and F-03, two entries in the PRD's list of unknowns:

- model IDs and versions, evaluators, APIs and SKUs
- countries of use, contracts and rate limits
- retirement dates and successor models
- usage and unit prices

Do not select a model on the basis of old GA or retirement dates that have not been verified, or of the claim that “a small model suffices.”
