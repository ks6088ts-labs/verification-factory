# Q03 GitHub: boundaries between supply chains and business runtimes

English | [日本語](./Q03_github.ja.md)

**Question:** what can this project safely use GitHub and Copilot for, and what do they leave uncovered?

**Conclusion:** GitHub is a candidate for reviewing and testing nonconfidential kits and synthetic assets. Copilot helps developers write them. Neither one is the runtime for the five AI agent roles, and using them does not mean that the implementation is complete. Confidential bank material must stay out of both.

**Status:** as of 2026-11-02. Shared status and limitations: [documentation index](../README.md#terminology-and-limitations).

## Sources and verification scope

Four sources were read again on 2026-11-02: Q03-S003, Q03-V01, Q03-S011 and Q03-S012. The others are references kept from earlier research and were not rechecked.

| ID | Primary source | Treatment |
| --- | --- | --- |
| Q03-S001 | [GHE data residency](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/about-github-enterprise-cloud-with-data-residency) | Old research reference. Recheck the contract, countries and scope of storage before adoption |
| Q03-S002 | [Stored-data scope](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/about-storage-of-your-data-with-data-residency) | Old research reference. Check the exceptions for telemetry, support and individual features |
| Q03-S003 | [Copilot data residency](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/github-copilot-with-data-residency) | Rechecked 2026-11-02. It covers the US and the EU, so it cannot serve as evidence of domestic inference in Japan |
| Q03-S004 | [GHE networking](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/network-details-for-ghecom) | Old research reference. The location of a runner differs from the location of model inference |
| Q03-S014 | [Artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations) | Reference for the concept of provenance. Check the plan and signing infrastructure before implementation |
| Q03-V01 | [SLSA v1 Build Level 3](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/increase-security-rating) | Rechecked 2026-11-02. It explains reusable workflows, attestations, and how a consumer verifies the issuer and the workflow |
| Q03-S009 | [Copilot plans](https://docs.github.com/en/copilot/get-started/plans) | Old price input to Q08. Not retrieved again |
| Q03-S011 | [Actions pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing) | Rechecked 2026-11-02. Linux 8-core costs USD 0.022/minute |
| Q03-S012 | [GitHub Advanced Security pricing](https://github.com/security/plans) | Rechecked 2026-11-02. Secret Protection costs USD 19 and Code Security USD 30 per active committer-month |
| Q03-S013 | [GitHub pricing](https://github.com/pricing) | Old price input to Q08. Not retrieved again |

One citation was corrected. The old Q03-S012 pointed to pricing, not to SLSA, so the explanation of SLSA now cites Q03-V01.

Before adoption, check the billing unit, contract, plan and included usage.

## Application to current design

**What may go to GitHub.** Only nonconfidential code that we are authorized to use, specifications that may be published, and synthetic assets fabricated from scratch. Do not send a bank's confidential source code, actual profile values, detailed logs or secret expected answers to central CI. The same rule applies to self-hosted runners, so inspect their logs, artifacts and exception paths as well.

**How a bank should receive a kit.** The bank retrieves a signed OCI kit from a domestic container registry (ACR). It then verifies the digest, the trusted issuer, the workflow and the allowed version. A signature and its provenance show where the kit came from. They do not show that its content is correct, so an independent oracle (the checker that decides pass or fail), tests and review are still needed.

**What GitHub's own controls do not cover:**

- Push protection detects particular patterns. It does not fully prevent the loss of customer or business information. Combine it with separated access, a schema that lists what may be sent, inspection and auditing.
- An exclusion or policy set on a repository may not apply to every Copilot client or feature. Check the coverage of each feature, and do not handle confidential data on a path that cannot be controlled.
- Bringing your own domestic model does not make auxiliary models, tools, logs and telemetry domestic.

## Correction of implementation assets

The first edition of this research listed `src/agent_harness`, a YAML file for scoring, agents dedicated to that harness and fixed demo output. None of them could be confirmed as assets supplied for this case. The claims built on them are withdrawn: “existing MVP”, “shortest implementation” and “end-to-end flow already covered”.

The implementation and acceptance that are required are described in the [PRD](../prd.md) and the [validation plan](../validation.md). Commands for files that do not exist must not be presented as instructions to run.

## What is still unknown

- The contract, country coverage, storage scope and feature exceptions of GitHub Enterprise data residency.
- Which plan and signing infrastructure would be used for attestations.
- The current Copilot and GitHub plan prices, which were not retrieved again.
