# Q02 Domestic deployment, sovereignty and in-bank inference

English | [日本語](./Q02_sovereign_hybrid.ja.md)

**Question:** when does a bank need its own infrastructure for inference, and what has to be checked before calling a deployment sovereign?

**Conclusion:** start with domestic PaaS if it meets the requirements, because it takes less work to operate. Azure Local is an alternative for banks that must run disconnected or restrict who operates the system. It is not a uniform requirement for every bank. Domestic inference alone does not establish sovereignty.

**Status:** as of 2026-11-02. Shared status and limitations: [documentation index](../README.md#terminology-and-limitations).

## Sources and verification scope

Only the first source was read again this time.

| ID | Primary source | Status |
| --- | --- | --- |
| Q02-S001 | [Foundry Local on Azure Local](https://learn.microsoft.com/en-us/azure/azure-sovereign-clouds/private/foundry-local/overview) | Rechecked 2026-11-02. It is in preview. The page covers Arc-enabled Kubernetes, CPU and GPU, local evaluation and disconnected environments |
| Q02-S002 | [Retail Prices API](https://prices.azure.com/api/retail/prices) | Old price inputs to Q08. Individual prices not retrieved again |
| Q02-S003 | [Confidential Ledger residency](https://learn.microsoft.com/en-us/azure/confidential-ledger/data-residency) | Old research reference, not retrieved again. Before deployment, check where data is replicated in the chosen country and whether that can be changed |

## Sovereignty checks

Sovereignty covers five areas. The right-hand column lists shortcuts that do not answer the question.

| Area | What to verify | Not sufficient |
| --- | --- | --- |
| Data | Original messages, customer data, source code, logs, backups and restore destinations | Checking only that inference is domestic |
| Operations | Operators, privileged administration, maintenance and support, outsourcing | Assuming that a domestic datacenter complies |
| Keys | Generation, storage, recovery and administrative rights | Checking only that customer-managed keys (CMK) are in use |
| External dependencies | Licensing, model downloads, updates, revocation queries and management communications | Assuming that local inference means fully offline |
| Responsibility | Control by the bank and by the alliance, incident response, approval of exceptions | Using a product certification in place of the customer's own compliance review |

## Comparison and decision

1. **Start with domestic PaaS.** If it meets the requirements, evaluate the configurations with the least operating work first. Conditions still have to be checked for each country, SKU and contract.
2. **Compare in-bank infrastructure** where a bank must operate while disconnected or has constraints on who may operate the system.
3. **Choose the inference software on its merits.** KAITO, Foundry Local and other self-hosted options should be compared on supported hardware, OS and Kubernetes, model terms, support, quality and latency. KAITO is not an unconditional default.
4. **Do not assume that compatible APIs behave alike.** An OpenAI-compatible API makes it easier to move between products, but tool calls, state, errors and safety may still differ.
5. **Test with synthetic data.** Cover equivalence, disconnecting and reconnecting, expired permits and failed updates. Do not treat production use of a preview as already decided.

## What is still unknown

- The actual country, the operators and the procurement prices.
- The hardware and GPUs, and the model quality that is required.
- Management communications, and the conditions under which disconnected operation is offered.

A scheduled GA event is not evidence that the design works.

Related: [PRD](../prd.md), [ADR-B01](../adr/ADR-B01_in-bank-infrastructure-when-justified.md).
