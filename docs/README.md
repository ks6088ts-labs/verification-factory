# Documentation index

English | [日本語](./README.ja.md)

Use this page to find the right document. It is also the one place that defines the evidence labels, the shared limitations and the order of authority between documents. For what the system is and how to run it, start with the [reference implementation](../README.md).

The proposal in brief: when many participants migrate together, each one should prove that it is ready to switch. AI agents may help to produce that evidence, but they never act on production. An independent rule checker decides the test results, people approve each step, and detailed evidence stays with the participant. The worked example is a fictional group of banks that replaces a shared payment gateway. The design starts with the smallest set of components and adds a product only when a need has been shown.

## Find a document

Each question has one guide. The third column holds the detail and the reasons.

| You want to | Read | Detail |
| --- | --- | --- |
| Reuse the asset for another migration | [Reuse guide](./reuse.md): fit, requirements, what to replace, how it was built, what went wrong | [verigate accelerator](../accelerator/README.md), a self-contained toolkit. Its [white paper](../accelerator/docs/white-paper.md) explains why a pass count misleads |
| Judge the design and its trade-offs | [Design guide](./design.md): decisions, six reusable patterns, monitoring and rollback, how the limits are enforced | [ADRs](./adr/README.md), [comparison of approaches](./research/implementation-approach-comparison.md), [research notes](./research/README.md), [past payment-system cases](./research/payment-rail-cases.md) |
| Know what is required | [PRD](./prd.md): scope, user stories, acceptance criteria and thresholds | [Scope](./prd.md#31-in-scope) |
| Review security and AI risk | [Threat model](./threat-model.md) | ADR-I07, ADR-I08 and ADR-I09 in the [ADR index](./adr/README.md) |
| Check a claim before you use it | [Evidence index](./evidence/README.md): the original records (`EV-*.json`) | [Validation plan](./validation.md): procedures, thresholds, results and [where the test assets come from](./validation.md#12-where-the-verification-assets-come-from) |
| Run or deploy the system | [Reference implementation](../README.md#run-it-locally) | [Deployment guide](../infra/DEPLOY.md) |
| Operate it, release it or take a release back | [Operations guide](./operations.md): service levels, owners, runbooks, test levels, releases, data retention, recovery | [Deployment guide](../infra/DEPLOY.md) |
| Change the agents for a company or run them from an IDE | [Agent harness](./agent-harness.md) | [ADR-I10](./adr/ADR-I10_shared-copilot-sdk-harness.md) |
| Understand the whole project for the first time | [White paper on the web](https://ks6088ts-labs.github.io/verification-factory/): the problem, the gap, the pattern of four boundaries, architecture, evidence, trade-offs, when to use it and lessons | Its source is [site/](../site/). It explains these documents and never overrides them |
| Try the idea without a cloud account | [Tenant-settings experiment](../accelerator/docs/verification.md#4-judge-every-participant-with-its-own-settings) | It shows how a correct system can fail when it is judged with another participant's settings |

### Diagrams

The [reference implementation](../README.md#architecture) introduces the architecture, and the [infrastructure guide](../infra/README.md#dependencies-and-connectivity) explains the diagrams, dependencies and connections. [tools/gen_diagrams.py](../tools/gen_diagrams.py) generates them ([instructions](../infra/README.md#updating-diagrams)).

[01 Overview](./images/01-overview.drawio.svg) · [02 Bank stamp](./images/02-bank-stamp.drawio.svg) · [03 Federation](./images/03-federation.drawio.svg) · [04 Network and security](./images/04-network-security.drawio.svg) · [05 Identity and access](./images/05-identity-access.drawio.svg) · [06 Monitoring, evaluation and operations](./images/06-observability-ops.drawio.svg) · [07 CI/CD](./images/07-cicd-deploy.drawio.svg) · [13 Resource dependencies](./images/13-resource-dependencies.drawio.svg) · [14 Connectivity map](./images/14-connectivity-map.drawio.svg)

[08 Verification run](./images/08-flow-verification-run.drawio.svg) (UC-01/02/03) · [09 Evidence review and receipts](./images/09-flow-evidence-receipt.drawio.svg) (UC-06) · [10 Wave approval](./images/10-flow-cab-approval.drawio.svg) (UC-04) · [11 Monitoring](./images/11-flow-wave-monitoring.drawio.svg) (UC-05) · [12 Evaluation, isolation and restore checks](./images/12-flow-assurance-ops.drawio.svg)

## Terminology and limitations

Other documents link here instead of repeating this section.

### Current status (2026-12-31)

- The current design ran end to end in Azure Japan East on 2026-12-12, 2026-12-25, 2026-12-27 and 2026-12-31. The full rounds of 2026-12-12, 2026-12-27 and 2026-12-31 have the overall verdict **fail**, with recorded reasons ([results](./validation.md#9-results-and-completion-decisions)). On 2026-12-31, the only reason was one inconclusive access check, and all 30 bank runs reached the expected verdict.
- In every run, one account held every human role. Separation of duties between people has therefore not been shown on Azure.
- The value of AI-assisted testing depends on the model. With equal numbers of tests on 20 new defects, `gpt-6.3-astra` found 95%, random choice 89% and `gpt-4.1-mini` 8%, because it stopped after 6.5 tests on average; random choice with as few finds 23% ([EV-HOLDOUT](./evidence/azure/EV-HOLDOUT.20261231.json)). The lead over random choice, 5.7 points with a 95% interval of 0.7 to 10.8 ([EV-ANALYSIS](./evidence/local/EV-ANALYSIS.json)), is smaller than the 10 points required in advance, so an advantage is not shown. A comparison inside Azure on 40 other defects did not show one either: 52% against 50%, with 83 of 200 runs stopped by refused model requests, and 88% against 82% on the 22 defects without a refusal, a view chosen after the run ([EV-ANALYSIS-AZURE](./evidence/local/EV-ANALYSIS-AZURE.json)). On the ten defects that all five models could test, also chosen after the run, they found between 16% and 90%, and random choice 89% ([comparison](./validation.md#one-result-for-ai-hides-large-differences-between-models)).
- Since 2026-12-31, the default model is `gpt-6.3-astra`. It may process requests anywhere in the APAC data zone, so it is allowed for synthetic data only and does not meet HG-RES. It has run end to end on Azure in five rounds ([round 4](./validation.md#round-4-2026-12-31-on-azure), [ADR-I03](./adr/ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.md)).
- Records dated 2026-11-02 describe an older version. Do not combine them with later records to claim a pass.

### What has not been shown

- **Real banks.** All data is synthetic and both banks are fictional. A simulated result does not show how a real migration, recovery or audit would go.
- **Savings.** Nobody has measured the human effort, so the 70% reduction and the USD 20 million are goals from the scenario.
- **Acceptance.** No full rehearsal with people, no independent acceptance and no external publication has taken place. Recordings of an older version made by the requester exist. No customer has agreed to anything.

The [evidence index](./evidence/README.md) also describes known problems in old records: safety checks, access verdicts and usage totals.

### Evidence labels

| Label | Meaning |
| --- | --- |
| Given | An assumption from the scenario. It is not a result |
| External fact | A fact confirmed in a primary source, within the scope that was checked. Check availability, features and prices again before adoption. Not every public URL was retrieved again |
| Proposal, hypothesis | A design choice, goal or estimate |
| Measurement | A result with its conditions, version and original record. Only entries in the [evidence index](./evidence/README.md) count as measurements |
| Unconfirmed, not performed | Evidence is missing. Never read this as success or as zero cases |

## Layout and authority

Each guide in `docs/` answers one question, and each directory has one role and at most one level of subdirectories. Extend the guide that already covers a topic before you add a file. Procedures stay beside what they operate: deployment and diagrams in [infra/](../infra/README.md), the toolkit in [accelerator/](../accelerator/README.md).

```text
docs/
├── README.md            # this page: where to start, terms, limitations, authority, maintenance
├── prd.md               # proposed product requirements and acceptance conditions
├── design.md            # decisions, trade-offs, reusable patterns, how the limits are enforced
├── threat-model.md      # threats, controls and tests
├── validation.md        # procedures, thresholds, results, origin of the test assets
├── operations.md        # service levels, runbooks, releases and data retention
├── reuse.md             # how to apply the asset elsewhere, how it was built, lessons
├── agent-harness.md     # company-configurable Copilot SDK harness
├── adr/                 # architecture decision records (ADR IDs are fixed; English file stems)
├── research/            # implementation-approach comparison, primary-source research, past cases
├── evidence/            # measured records and the generated evidence index (paths fixed; used by code)
└── images/              # generated diagrams (*.drawio.svg; do not hand-edit), screenshots and the README cover (paths fixed)
```

If two documents disagree, the one higher in this list is correct. Guides explain these documents and never override them.

1. **Requirements and acceptance conditions:** the [PRD](./prd.md). It covers the Asia-Pacific region with two fictional banks and synthetic data.
2. **Design rationale:** the [comparison](./research/implementation-approach-comparison.md) and the [ADRs](./adr/README.md), cited by ID. Japanese reference scenarios and older comparisons are not product requirements.
3. **Evidence:** the [validation plan](./validation.md) for procedures, and the JSON records in the [evidence index](./evidence/README.md) for results.

“Design adopted” in an ADR means a decision within this proposal. It does not mean that a bank, change board or regulator has approved it.

## Documentation maintenance

Follow [AGENTS.md](../AGENTS.md) and the [documentation instructions](../.github/instructions/documentation.instructions.md).

- English `.md` files are canonical. Update the complete Japanese translation (`.ja.md`) in the same change.
- Public documents never link to private material. Publish only with `make public-snapshot`.
- Check your changes with `make docs-check`, which downloads the pinned ISO 20022 schemas if they are missing, then runs `tools/check_docs.py`, `tools/analyze_holdout.py --check`, `tools/check_public.py` and `uv run python tools/evidence_index.py --check`.
- Regenerate the evidence index with `uv run python tools/evidence_index.py`. Do not edit it by hand.
