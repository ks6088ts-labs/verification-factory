# ADR index

English | [日本語](./README.ja.md)

This page is for readers who want to know why the system is designed as it is. It lists every architecture decision record (ADR) with its decision and status, so you can see which one to open. Start with [ADR-001](./ADR-001_minimum-configuration-centered-on-c.md), the overarching decision: build a small configuration around versioned test kits, and add other products only when a measured need justifies them.

**Status (2026-11-25):** these are decisions within this proposal. They do not show that a customer has approved anything or that the work has been implemented. [ADR-000](./ADR-000_decision-record-operating-rules.md) explains what each status means, and the requirements are in the [PRD](../prd.md). What has been run and what has not been shown is kept in the [documentation index](../README.md#terminology-and-limitations).

ADR IDs never change. A filename may describe an older version of a decision, so if the filename and the text disagree, follow the text.

## Shared invariants

These rules hold in every ADR. Later ADRs build on them and state only what they add. The codes in parentheses are the ADRs that set each rule.

- **The bank worker owns everything that matters for a result.** It alone holds state, leases, budgets, signing keys, commits and verdict records. Hosted agents, sandboxes and IDE bridges hold none of these (I02, I05, I08).
- **Agents only write drafts.** The independent oracle decides the result, and the worker verifies it again before committing it (I04).
- **The limits are enforced by code outside the LLM.** They are each agent's charter (what it may do), typed tools, checks of the SimPermit (the permit for a drill), the oracle and the points where a person must decide. Profiles and policies can only make these limits stricter (A03, I07).
- **Something that is missing or failed is never a pass.** It is recorded as Unknown or Incomplete, never as Passed. No component holds production credentials or a path to payments (E07).
- **`accelerator/` stands alone.** The factory depends on it, and it never depends on the factory (I12).

## Decisions

The letters A to E in the decisions below are the five options compared in [ADR-001](./ADR-001_minimum-configuration-centered-on-c.md): A centralized managed, B in-bank edge, C managed as code, D low-code and E comprehensive hybrid. A1 to A5 are the agent roles: understanding, conversion tests, drills, monitoring and evidence.

| ADR | Decision | Status |
| --- | --- | --- |
| [000](./ADR-000_decision-record-operating-rules.md) | How to write and read these records, and what each status means | Design adopted |
| [001](./ADR-001_minimum-configuration-centered-on-c.md) | Build a minimum configuration on option C. Option E is not a mandatory destination | Design adopted |
| [A01](./ADR-A01_reject-centralized-hosted-agents.md) | Do not collect bank details at the centre. Hosting agents inside each bank is covered by I08 | Rejected / partly superseded by I08 |
| [A02](./ADR-A02_domestic-models-and-capacity-billing.md) | Choose models by evaluating those that run in the country. Decide on reserved capacity (PTU) separately | Principle adopted; version undecided |
| [A03](./ADR-A03_deterministic-guardrails-with-optional-apim.md) | Enforce permissions and verdicts in code, not in prompts. Add an API gateway (APIM) only when needed | Principle adopted; APIM opt-in |
| [B01](./ADR-B01_in-bank-infrastructure-when-justified.md) | Use infrastructure inside a bank only when domestic PaaS cannot meet that bank's requirements | Conditional extension |
| [B02](./ADR-B02_verify-kits-at-consumption-optional-gitops.md) | Each bank verifies a test kit before using it. The alliance cannot write to the bank | Principle adopted; GitOps optional |
| [B03](./ADR-B03_in-bank-inference-by-suitability.md) | Choose software for running models inside a bank by checks and evaluation, not because it reaches general availability | Conditional extension |
| [C01](./ADR-C01_version-kits-rules-and-evaluations.md) | Keep kits, rules and evaluations under version control. Give central CI synthetic assets only | Design adopted |
| [C02](./ADR-C02_copilot-limited-to-nonconfidential-assets.md) | Give the Copilot used for development only authorized assets that are not confidential | Principle adopted; optional |
| [C03](./ADR-C03_verify-kit-provenance-at-consumption.md) | Check where each kit was built before using it. Claim SLSA L3 only with evidence | Principle adopted; L3 unproven |
| [D01](./ADR-D01_copilot-studio-as-alternative.md) | Build the MVP code-first. Keep Copilot Studio (low-code) as an alternative, tested on the same conditions | Alternative |
| [D02](./ADR-D02_teams-for-notifications-not-approval.md) | Teams may notify people and link to a decision. It may not record an approval | Conditional extension |
| [D03](./ADR-D03_document-retention-when-required.md) | Keep original records inside each bank. Add retention products only when a requirement calls for them | Conditional extension |
| [E01](./ADR-E01_role-boundaries-before-products.md) | Define the boundaries between roles first, then decide on each product separately | Principle adopted; extensions conditional |
| [E02](./ADR-E02_per-bank-boundaries.md) | Separate identities, data and API access for each bank. Verify separate production tenants later | Principle adopted; deployment undecided |
| [E03](./ADR-E03_saas-copilot-processing-boundaries.md) | Check where each SaaS feature processes data. Never send it confidential data without review | Design adopted |
| [E04](./ADR-E04_evaluation-gated-model-changes.md) | Accept a change of model, prompt or tool only after a fixed evaluation | Design adopted |
| [E05](./ADR-E05_deterministic-cutover-monitoring.md) | Monitor cutovers with fixed rules. Add a second monitor only if measurements show an improvement | Principle adopted; extensions conditional |
| [E06](./ADR-E06_evidence-gated-staged-rollout.md) | Move through the PRD stages G0–G5 only when evidence supports it | Design adopted |
| [E07](./ADR-E07_single-decision-authority.md) | Keep one authoritative record of each decision, apart from notifications and execution gates | Principle adopted; integration optional |
| [I01](./ADR-I01_python-uv-and-terraform-azd.md) | Write the system in Python (managed with uv) and deploy it with Terraform and azd | Design adopted; implemented |
| [I02](./ADR-I02_sql-persisted-state-graph-and-role-agents.md) | Save each stage of a run in SQL so that an interrupted run can resume. I10 now decides how agents are run | Design adopted |
| [I03](./ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.md) | Choose the model by a fixed evaluation. The default is `gpt-6.3-astra` in the APAC data zone, for synthetic data only; a setting returns to in-country models. A fixed sweep runs before the agent. On unused defects the agent found 0.95 and random choice 0.89, less than the required lead of 0.10. With gpt-4.1-mini it was 0.08 | Default adopted 2026-12-31, run on Azure the same day; selection blocked |
| [I04](./ADR-I04_isolate-oracle-image-identity-auth.md) | Give the oracle its own container image, identity and authentication, so that agents cannot read the answers | Design adopted; access denial shown on Azure |
| [I05](./ADR-I05_keys-and-trust-under-enforced-private-networking.md) | Create keys through Azure Resource Manager (ARM), obtain public keys from Key Vault and use private networking only | Design adopted; changed in deployment |
| [I06](./ADR-I06_single-deterministic-monitor-batch-evaluation.md) | Run one monitor that applies fixed rules to events in batches | Rerun in an Azure job on 2026-12-12; Azure SQL path unmeasured |
| [I07](./ADR-I07_opt-in-runtime-policy-as-code.md) | Offer an optional policy that restricts agents while they run. Record what they did without recording content | Design adopted; local opt-in, not deployed |
| [I08](./ADR-I08_in-bank-foundry-hosted-agents.md) | Optionally run A1, A2 and A5 as hosted agents inside each bank. The worker still verifies their output | Design adopted; local opt-in, not deployed |
| [I09](./ADR-I09_aca-sandboxes-for-drills-and-candidates.md) | Optionally run drills and the converters under test in disposable sandboxes on Azure Container Apps (ACA) | Conditional extension (preview); local opt-in, not deployed |
| [I10](./ADR-I10_shared-copilot-sdk-harness.md) | Run every agent through one Copilot SDK runner. IDEs reach it through MCP | Design adopted; workers on Azure 2026-12-12 |
| [I11](./ADR-I11_declarative-oracle-and-domain-packs.md) | Write the oracle's rules as data instead of code. It reproduces all 7,481 verdicts of the earlier version | Design adopted; on Azure 2026-12-12 |
| [I12](./ADR-I12_self-contained-accelerator-one-way-dependency.md) | Keep the accelerator self-contained, so that it can be used without this project | Design adopted; enforced in CI, unpublished |

Related documents: [Main comparison](../research/implementation-approach-comparison.md), [Source verification scope](../research/README.md), [Validation plan](../validation.md)
