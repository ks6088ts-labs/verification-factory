# Research notes and source verification scope

English | [日本語](./README.ja.md)

These notes are for readers who want to check the reasoning behind the technology choices. They show which sources were read, what each source does and does not establish, and what still has to be checked before adoption.

The current recommendation is the minimum configuration described in the [PRD](../prd.md). It replaces earlier selections that rested on three assumptions: that the design must converge on option E (a hybrid with a specialized platform for each role), that Japan-specific deadlines apply, and that an existing agent harness could be reused. Nobody had verified that harness.

**Status:** as of 2026-11-02. Measured results and gaps are in the [evidence index](../evidence/README.md). Shared status and limitations are in the [documentation index](../README.md#terminology-and-limitations).

## Reading order for the implementation research

1. [Main comparison](./implementation-approach-comparison.md): options A–E, the hard gates, the requirements derived from past cases (MRs), the current recommendation and what would overturn it.
2. [ADR index](../adr/README.md): the architecture decision records, with the scope, alternatives and validation of each decision.
3. [Research notes](#research-notes): the primary sources that were checked and the uncertainty that remains.
4. [Past cases](payment-rail-cases.md): the canonical record of the facts from which requirements were derived.
5. [Documentation index](../README.md): the way to the validation plan and the standalone guidance.

## Research notes

**Reading a source, confirming that a product has a feature, and validating it in this project are three different things.** Each note collects the evidence needed for current decisions. Some earlier notes, numbered R and N, have been lost, and references to them do not count as evidence.

Japan is a reference example. Domestic PaaS, a country's regulations, general availability (GA) or a price list do not by themselves show that a product suits the scenario. Q08 keeps the old cost calculation so that it can be audited. It is not an estimate for the current MVP.

| Note | Role | Issues rechecked in this revision |
| --- | --- | --- |
| [Q01](./Q01_azure_agent_platform.md) | Agent platforms and models | Agent Service regions, hosted agents, inference within a geography, storage by stateful APIs |
| [Q02](./Q02_sovereign_hybrid.md) | Sovereignty and in-bank inference | The preview of Foundry Local on Azure Local and what it can run |
| [Q03](./Q03_github.md) | Supply chain and development assistance | Regional processing by Copilot, SLSA, and prices for Actions 8-core, Secret Protection and Code Security |
| [Q04](./Q04_m365_copilot_studio_purview.md) | Low-code and human decisions | Power Platform processing locations, Teams storage, administrator bypass in Pipelines |
| [Q05](./Q05_fabric.md) | Optional analytics and duplicated monitoring | Copilot settings for out-of-region processing, the role of Activator |
| [Q06](./Q06_resilience_ops_observability.md) | Faults, monitoring and recovery | Limits of approval checks. Other product conditions must be checked before adoption |
| [Q07](./Q07_japan_reference.md) | Japan as a reference | Deadlines and scope were reconciled across sources. The latest legal texts and timelines were not verified again |
| [Q08](./Q08_pricing_cost_inputs.md) | Audit of the old cost model | The embedded calculation was reproduced and the Retail Prices API specification was checked. Individual Azure meter prices were not retrieved |
| [Q09](./Q09_testing_and_llm_evaluation.md) | Test methods, LLM evaluation and readiness evidence | 16 papers and official reports and 6 product pages, opened on 2026-12-31. Agreement and disagreement with the project's own results. Not a systematic review |

## Recording rules

- `Qnn-Snnn` identifies an original source. `Qnn-Vnn` identifies a reference added in this revision. Do not cite an ID that does not exist or that belongs to a different source.
- “Rechecked” means that the text on the stated issue was read again. It does not cover every feature, every region or the whole document.
- “Old research reference” means that the link has been kept from earlier research. It does not guarantee that the page can still be reached, that it is the latest version or that its prices are current.
- Record these separately: the text of a specification or law, GA or preview status, SKU, region, date and contract conditions.
- If a source cannot be retrieved, do not fill the gap with a guess. The canonical ISO 20022 catalogue returned 403 again in this revision, so F-01 in the PRD's list of unknowns remained unresolved.
- The [ECB announcement postponing T2](https://www.ecb.europa.eu/press/pr/date/2022/html/ecb.pr221020~432ea01228.en.html) was rechecked: incomplete user testing caused the delay. Do not claim that every other case was retrieved again.
