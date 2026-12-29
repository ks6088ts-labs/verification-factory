# Q08 Prices and assumptions in the old cost estimate (reference, not adopted)

English | [日本語](./Q08_pricing_cost_inputs.ja.md)

**Question:** what prices and assumptions did the old cost estimate for options A–E use, and can its arithmetic be reproduced?

**Conclusion:** the arithmetic can be reproduced, but the result cannot be used for a decision today. This note is kept so that the old assumptions can be audited. It is not evidence for the budget of the current MVP, for a ranking of the options or for return on investment (ROI). The options themselves are described in the [implementation comparison](./implementation-approach-comparison.md#4-comparison-and-decisions-for-ae).

**Status:** as of 2026-11-02. The prices of individual Azure meters were not retrieved again. [Q03](./Q03_github.md) records which GitHub prices were rechecked. Shared status and limitations: [documentation index](../README.md#terminology-and-limitations).

| Item | Value |
| --- | --- |
| Research date | 2026-10-27 13:23 JST, when the Azure Retail Prices API was queried |
| Scope | List prices (USD, consumption) used in the cost estimate for five options, and the assumptions of that estimate |
| Method | The Azure Retail Prices API (`https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview`), with filters such as `armRegionName eq 'japaneast'`. GitHub and M365 prices came from the official pricing pages (Q03 and Q04) |
| Sources | One new source (Q08-S001, the API), plus the pricing sources in Q03 and Q04 |

Labels in this note: [inference] marks an estimate or interpretation, and [unconfirmed] marks a value that has no confirmed source.

## ① Key points

1. **Tokens for generative AI cost little.** In this model, a deterministic oracle decides pass or fail, and LLMs only generate and explain. Under these conditions, 30 banks × 6 cycles × 5,000 cases cost about USD 2,900 with gpt-4.1-mini on domestic Standard [inference].
2. **Most of the cost lies elsewhere.** It comes from **labor**, to build the factory (the verification system) and bring member banks on board, and from the **execution environment for each bank**, which is a PaaS stamp or Azure Local.
3. **Option B is the most expensive.** It places Azure Local at every bank, and its total cost of ownership (TCO) is about three times that of A and C. The causes are hardware, assumed at USD 150,000/bank, and 0.5 FTE of operating work per bank.
4. **Fabric F64 must not be carried over as a given.** The old calculation treats it as a fixed cost common to all options. The current MVP does not require it. Compare capacity, viewer licenses and processing volume before using this assumption.

## ② Unit prices (list prices, USD)

| Category | Item (meterName / skuName) | Price | Unit | Source |
| --- | --- | --- | --- | --- |
| Model | gpt 4.1 mini Inp regnl Tokens | 0.0005 | 1K tokens | Q08-S001 |
| Model | gpt 4.1 mini Outp regnl Tokens | 0.0019 | 1K tokens | Q08-S001 |
| Model | text-embedding-3-large-regional Tokens | 0.0002 | 1K tokens | Q08-S001 |
| Model | GPT 5 Inpt Glbl / outpt Glbl (reference: Global, not domestic processing) | 1.25 / 10.00 | 1M tokens | Q08-S001 |
| Model | Provisioned Managed Regional Unit | 2.46 | PTU-hour | Q08-S001 |
| Model | Provisioned Managed Data Zone Unit / Global Unit (reference) | 1.20 / 1.00 | PTU-hour | Q08-S001 |
| Agent | Foundry Agents Hosted vCPU Usage | 0.10934 | vCPU-hour | Q08-S001 |
| Agent | Foundry Agents Hosted Memory Usage | 0.01298 | GiB-hour | Q08-S001 |
| Safety | Content Safety Standard Text Records | 0.375 | 1K records | Q08-S001 |
| Compute | D4s v5 / D8s v5 (Linux) | 0.248 / 0.496 | hour | Q08-S001 |
| Compute | DC4as v5 (confidential VM, Linux) | 0.224 | hour | Q08-S001 |
| Compute | NC24ads A100 v4 / NC40ads H100 v5 (Linux) | 5.326 / 10.121 | hour | Q08-S001 |
| Compute | Container Apps Dedicated vCPU / Environment | 0.0571 / 0.145 | hour | Q08-S001 |
| Gateway | API Management Premium v2 Unit / Standard v2 Unit | 3.8356 / 0.9589 | hour | Q08-S001 |
| Gateway | API Management Self-hosted Gateway (Standard v2 / Premium v2) | 0.3425 | hour | Q08-S001 |
| Network | Azure Firewall Standard Deployment / Capacity Unit | 1.25 / 0.07 | hour | Q08-S001 |
| Search | Azure AI Search Standard S1 Unit | 0.444 | hour | Q08-S001 |
| Monitoring | Log Analytics Analytics Logs Data Ingestion (after 5 GB/day free) | 3.34 | GB | Q08-S001 |
| Monitoring | Azure Monitor Basic Logs Data Ingestion | 0.725 | GB | Q08-S001 |
| Monitoring | Log Analytics Data Retention | 0.15 | GB/month | Q08-S001 |
| Drills | Azure Chaos Studio Essential Action-Minute | 0.10 | action-minute | Q08-S001 |
| Keys | Key Vault Premium HSM-protected Advanced Key | 5.0 (2.5 from 250 onward) | key/month | Q08-S001 |
| Storage | Blob Hot LRS Data Stored | 0.02 | GB/month | Q08-S001 |
| Analytics | Fabric Compute Pool Capacity Usage CU | 0.21 | CU-hour (F64 = USD 13.44/hour) | Q08-S001 |
| Analytics | OneLake Storage Hot / Cool / Cold | 0.025 / 0.0138 / 0.005 | GB/month | Q08-S001 |
| Edge | Azure Stack HCI (Azure Local) Standard Monthly Service Fee | 0.33 | physical core/day | Q08-S001 |
| Edge | Azure Arc Kubernetes Policy / vCPU / Month (above 6 vCPU) | 3.0 | vCPU/month | Q08-S001 |
| Purview | Standard Data Security Processing Unit / Retention GB | 25.0 / 0.0082 | unit / GB-day | Q08-S001 |
| Copilot Studio | Pay As You Go Copilot Credit | 0.01 | credit | Q04-S005 |
| GitHub | Enterprise / Copilot Enterprise / Secret Protection + Code Security | 21 / 39 / 19+30 | user/month | Q03-S013, Q03-S009, Q03-S012 |
| GitHub | Actions Linux 8-core | 0.022 | minute | Q03-S011 |
| M365 | Agent 365 / M365 Copilot (departmental add-on) | 15 / 30 | user/month | Q04-S006, Q04-S004 |

The following prices could not be obtained: Azure Load Testing, Azure Confidential Ledger, pool charges for Managed HSM, and Cosmos DB serverless. The old table is therefore not a complete estimate.

The old calculation assumed that items that are small, or common to every option, cannot affect the conclusion. That assumption is withdrawn. A new estimate must not treat an item without a price as zero. It must assess the possible range and its effect.

## ③ Estimate assumptions [inference]

These are inputs chosen for the old calculation. None of them was measured.

| Assumption | Value | Rationale |
| --- | --- | --- |
| Period | 18 months (2026-12 to 2028-05) | The go-live of the eighth-generation Zengin system (2028-05) was taken as the deadline (Q07) |
| Banks / waves | 30 banks / 4 waves | Reference scenario in Q07 |
| Regression cycles | 6 per bank | Before each wave, after specification revisions and when a model is replaced (retirement in 2027) |
| Test cases | 5,000 per cycle (10 message types × 500) | Placeholder in the old calculation. The current B0 (the workload defined in the PRD) is 200/bank |
| LLM tokens | Generation: 2K input and 1K output per case. Explaining the 10% that fail: 3K input and 1K output | Amounts assumed in the old calculation, not measurements |
| Gateway understanding | Regional PTU 50 units × 8 hours × 22 days × 4 months (hourly deployment) | Placeholder in the old calculation. The model, minimum capacity, billing term and country are unconfirmed |
| Fault injection | 30 banks × 4 per month × 10 actions × 20 minutes | One drill a week |
| Simulation platform | Central pool: 40 D8s v5 at 50% utilization. Stamp for each bank: 3 D8s v5 at 50% utilization, an ACA environment, 1 GB/day of logs and an APIM self-hosted gateway | Runs the twin, the oracle and the kit |
| Azure Local (option B and part of E) | 3 nodes × 32 cores per bank, hardware at USD 150,000 (assumed for a validated configuration without GPU), and 0.5 FTE of operations (an extra 0.4 FTE for E) | Hardware prices are not published, so these are [unconfirmed] assumptions |
| Labor | USD 10,000 per person-month (about JPY 1.5 million at USD 1 = JPY 150) | Assumed as a typical blended rate of a system integrator in Japan |
| Manual testing baseline | USD 28.57 million (the case's saving of USD 20 million divided by a 70% reduction) | Aligned with the given conditions of the scenario. The actual value is to be measured in the pilot |

## ④ Reproduced old assumptions (18-month TCO, USD)

Do not choose an option from this table alone, for three reasons:

- The reduction rates were not measured.
- The manual baseline was calculated backwards from the scenario's target. It is not independent evidence of a benefit.
- Several inputs are unverified: the CPU and GPU configuration of B, the operating effort per bank, the overlap between the central pool and the bank stamps in C, and the minimum capacity and billing term of the PTUs.

| Option | Cloud/licenses | Labor | Hardware capex | TCO | Assumed reduction | Savings | Net benefit | TCO/bank | Per test execution |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 0.64M | 2.94M | 0 | 3.58M | 68% | 19.43M | 15.85M | 119K | 3.97 |
| B | 0.70M | 6.30M | 4.50M | 11.50M | 60% | 17.14M | 5.64M | 383K | 12.78 |
| C | 1.04M | 2.54M | 0 | 3.58M | 70% | 20.00M | 16.42M | 119K | 3.98 |
| D | 0.48M | 3.88M | 0 | 4.36M | 35% | 10.00M | 5.64M | 145K | 4.85 |
| E | 1.01M | 3.28M | 0.45M | 4.75M | 70% | 20.00M | 15.25M | 158K | 5.28 |

**Why these reduction rates were assumed** [inference]:

- **A, C and E** automate a similar range of generation, execution and verdicts, so their rates are close.
- **A** is 2 percentage points lower. It replaces domestic execution at each bank (“run locally” in the case) with central execution, and this was expected to need extra coordination.
- **B** is lower because each bank's work to set up and maintain its environment counts as testing effort.
- **D** assumes that low-code cannot handle large-scale test generation, verdicts and fault injection. Automation is then limited to notifications, approvals and documentation.

### Sensitivity (net benefit, USD)

| Scenario | A | B | C | D | E |
| --- | --- | --- | --- | --- | --- |
| Baseline | 15.85M | 5.64M | 16.42M | 5.64M | 15.25M |
| Manual baseline −50% | 6.14M | −2.93M | 6.42M | 0.64M | 5.25M |
| Reduction −15 percentage points | 11.57M | 1.35M | 12.13M | 1.35M | 10.97M |
| Labor +30% | 14.97M | 3.75M | 15.65M | 4.48M | 14.27M |
| Worst (all three together) | 3.11M | −6.97M | 3.51M | −2.67M | 2.12M |

How to read the table [inference]:

- **A, C and E stay positive in these scenarios, which use the old inputs.** The table says nothing about ranges that were not examined or costs that were not estimated. Do not generalize it into “cost cannot distinguish the options.” B and D lose money in the worst case.
- **E and C differ by about USD 1.2M.** Do not call this a justified insurance premium. That would require measuring how much risk is reduced, and what benefit is gained, by monitoring the cutover at runtime, by domestic inference where Copilot cannot be used, and by controls on approvals and evidence.
- **The value of avoiding a failed cutover is not included.** A failure could stop all banks for one day. The scenario calls the value “incalculable” franchise value, and this note does not quantify it.

## ⑤ Unconfirmed / required checks

- [Unconfirmed] The minimum purchase of Regional PTUs for GPT-5 models, and whether hourly deployment is available.
- [Unconfirmed] The price of validated Azure Local hardware, which varies by OEM.
- [Unconfirmed] The actual effort of manual testing. Measure it for each stage under the [validation plan](../validation.md).

## ⑥ Sources

| ID | Publisher | Title | Verified | URL | Type |
| --- | --- | --- | --- | --- | --- |
| Q08-S001 | Microsoft | Azure Retail Prices REST API (japaneast and others; retrieved 2026-10-27 13:23 JST) | 2026-10-27 | https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview | Primary |
| Q08-S002 | Microsoft Learn | Azure Retail Prices REST API overview | 2026-10-27 | https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices | Primary |

## ⑦ Appendix: reproducible estimation script

The Python code below reproduces the arithmetic of section ④, including the sensitivity table. It was recalculated on 2026-11-02 and shortened without changing its output. There is no separate executable file.

The code uses fixed inputs and does not call an API. It does not verify that the inputs are correct, that the services can be procured or that there is a return on investment. Before using it for an estimate, check the assumptions inside the code as well, such as the additional rate for Arc configuration management.

<details>
<summary>cost_model.py (click to expand)</summary>

```python
"""Old cost model for the alliance scenario's options (list prices, Japan East, 2026-10-27; USD).

Period 18 months (2026-12 .. 2028-05). Assumptions: Q08 section 3.
"""

H, MONTHS, BANKS, WAVES = 730, 18, 30, 4  # hours/month, programme months, banks, waves
CYCLES_PER_BANK, CASES_PER_CYCLE = 6, 5000  # regression cycles per bank; 10 message types x 500 cases
LABOR = 10_000  # USD per person-month (blended, ~JPY 1.5M at 150 JPY/USD)
FACTORY_TEAM, HUMAN_APPROVERS = 40, 60  # GitHub engineers; CAB, CIO council, bank leads

P = dict(  # unit prices (section 2)
    d8s=0.496, dc4as=0.224, nc24a100=5.326, aca_dedicated_vcpu=0.0571, aca_env=0.145,
    hosted_vcpu=0.10934, hosted_mem=0.01298, apim_premv2=3.8356, apim_stdv2=0.9589, apim_shgw=0.3425,
    fw_std=1.25, la_gb=3.34, aisearch_s1=0.444, chaos_action_min=0.10, fabric_cu=0.21, onelake_gb=0.025,
    blob_hot_gb=0.02, ptu_regional=2.46, gpt41mini_in_1k=0.0005, gpt41mini_out_1k=0.0019, cs_text_1k=0.375,
    local_core_day=0.33,
    arc_k8s_vcpu_month=3.0 + 2.0,  # policy + config mgmt (config mgmt price assumed)
    gh_ent=21, copilot_ent=39, ghas=49, actions_8core_min=0.022, agent365=15, m365_copilot=30, cs_credit=0.01,
)

def llm_tokens_cost():  # generation 2k in/1k out per case; explanation of 10% failures 3k in/1k out
    k_in, k_out = CASES_PER_CYCLE * 2 + CASES_PER_CYCLE * 0.1 * 3, CASES_PER_CYCLE * 1 + CASES_PER_CYCLE * 0.1 * 1
    return BANKS * CYCLES_PER_BANK * (k_in * P["gpt41mini_in_1k"] + k_out * P["gpt41mini_out_1k"])

# Content safety screens 2 records per case; PTU: gateway understanding, 50 PTU x 8 h x 22 days x 4 months
# (hourly deployment); chaos: 30 banks x 4 drills/month x 10 actions x 20 minutes; Fabric: F64 + 500 GB OneLake.
def content_safety_cost(): return BANKS * CYCLES_PER_BANK * CASES_PER_CYCLE * 2 / 1000 * P["cs_text_1k"]
def ptu_cost(): return 50 * P["ptu_regional"] * 8 * 22 * 4
def chaos_cost(): return BANKS * 4 * 10 * 20 * P["chaos_action_min"] * MONTHS
def fabric_cost(): return 64 * P["fabric_cu"] * H * MONTHS + 500 * P["onelake_gb"] * MONTHS

def central_platform_month(scale=1.0):  # Japan East primary, Japan West warm DR
    m = (P["apim_premv2"] * H + P["fw_std"] * H * 2 + P["aisearch_s1"] * H  # AI gateway, hub FW x2, search
         + 10 * 30 * P["la_gb"] + 8 * P["d8s"] * H + 2000 * P["blob_hot_gb"])  # 10 GB/day logs, 8 D8s, 2 TB evidence
    return m * scale

# Shared simulation pool 40 x D8s_v5 at 50%; 5 hosted agents ~200 vCPU-hours/day with 2 GiB per vCPU;
# bank stamp 3 x D8s_v5 at 50% + ACA env + 1 GB/day logs + APIM self-hosted gateway;
# 3-node Azure Local with 32 cores each and AKS Arc 48 vCPU; 20 runner-hours per bank-cycle on 8-core runners.
def twin_compute_month_central(): return 40 * P["d8s"] * H * 0.5
def hosted_agents_month(): return 200 * 30 * P["hosted_vcpu"] + 200 * 30 * 2 * P["hosted_mem"]
def per_bank_paas_month(): return 3 * P["d8s"] * H * 0.5 + P["aca_env"] * H + 1 * 30 * P["la_gb"] + P["apim_shgw"] * H
def per_bank_local_month(): return 3 * 32 * P["local_core_day"] * 30 + 48 * P["arc_k8s_vcpu_month"]
def actions_cost(): return BANKS * CYCLES_PER_BANK * 20 * 60 * P["actions_8core_min"]

def option(name):
    common_build = 120  # person-months: oracles, twin, kit, evidence model, rollback engine
    c = dict(gh_ent=FACTORY_TEAM * P["gh_ent"] * MONTHS, fabric=fabric_cost(),
             llm_tokens=llm_tokens_cost(), content_safety=content_safety_cost())
    gh_ai = dict(copilot=FACTORY_TEAM * P["copilot_ent"] * MONTHS, ghas=FACTORY_TEAM * P["ghas"] * MONTHS)
    if name == "A":
        c.update(platform=central_platform_month() * MONTHS, twin_compute=twin_compute_month_central() * MONTHS,
                 hosted_agents=hosted_agents_month() * MONTHS, ptu=ptu_cost(), chaos=chaos_cost(),
                 agent365=20 * P["agent365"] * MONTHS)
        build, onboard_pm, ops_fte, capex_per_bank, reduction = common_build + 30, 3, 0.1, 0, 0.68
    elif name == "B":  # local inference and self-run chaos mesh
        c.update(platform=central_platform_month(scale=0.5) * MONTHS,
                 edge_fees=per_bank_local_month() * BANKS * (MONTHS - 6), ptu=0, chaos=0)
        build, onboard_pm, ops_fte, capex_per_bank, reduction = common_build + 60, 6, 0.5, 150_000, 0.60
    elif name == "C":
        c.update(platform=central_platform_month(scale=0.6) * MONTHS,
                 twin_compute=twin_compute_month_central() * MONTHS * 0.8,
                 bank_stamps=per_bank_paas_month() * BANKS * (MONTHS - 3), actions=actions_cost(),
                 **gh_ai, ptu=ptu_cost(), chaos=chaos_cost())
        build, onboard_pm, ops_fte, capex_per_bank, reduction = common_build + 20, 2, 0.1, 0, 0.70
    elif name == "D":
        c.update(platform=central_platform_month(scale=0.6) * MONTHS,
                 twin_compute=twin_compute_month_central() * MONTHS * 0.5,
                 m365_copilot=HUMAN_APPROVERS * P["m365_copilot"] * MONTHS,
                 agent365=HUMAN_APPROVERS * P["agent365"] * MONTHS, cs_credits=300_000 * P["cs_credit"] * MONTHS,
                 chaos=chaos_cost() * 0.5)
        build, onboard_pm, ops_fte, capex_per_bank, reduction = common_build + 40, 4, 0.2, 0, 0.35
    elif name == "E":
        c.update(platform=central_platform_month() * MONTHS,
                 bank_stamps=per_bank_paas_month() * (BANKS - 3) * (MONTHS - 3),
                 edge_fees=per_bank_local_month() * 3 * (MONTHS - 6), hosted_agents=hosted_agents_month() * MONTHS * 0.5,
                 actions=actions_cost(), **gh_ai, ptu=ptu_cost(), chaos=chaos_cost(),
                 agent365=20 * P["agent365"] * MONTHS)
        build, onboard_pm, ops_fte, capex_per_bank, reduction = common_build + 50, 3, 0.1, 0, 0.70
    cloud = sum(c.values())
    people = (build + onboard_pm * BANKS) * LABOR + ops_fte * BANKS * MONTHS * LABOR
    capex = capex_per_bank * BANKS
    if name == "E":  # 3 edge banks on Azure Local: hardware + 0.4 FTE extra ops each
        capex += 3 * 150_000
        people += 3 * 0.4 * (MONTHS - 6) * LABOR
    return dict(cloud=cloud, people=people, capex=capex, total=cloud + people + capex, reduction=reduction, items=c)

BASELINE = 20_000_000 / 0.70  # implied manual-test baseline from case (USD 20M at 70%)

if __name__ == "__main__":
    print(f"baseline manual testing (implied): {BASELINE:,.0f}")
    print(f"LLM tokens total: {llm_tokens_cost():,.0f}  PTU: {ptu_cost():,.0f}  chaos: {chaos_cost():,.0f}  fabric: {fabric_cost():,.0f}")
    print(f"central platform/mo: {central_platform_month():,.0f}  twin/mo: {twin_compute_month_central():,.0f}  hosted/mo: {hosted_agents_month():,.0f}")
    print(f"bank stamp/mo: {per_bank_paas_month():,.0f}  bank local/mo: {per_bank_local_month():,.0f}  actions total: {actions_cost():,.0f}")
    print("opt | cloud | people | capex | TCO | reduction | savings | net | per bank | per test")
    for n in "ABCDE":
        o = option(n)
        s = BASELINE * o["reduction"]
        pt = o["total"] / (BANKS * CYCLES_PER_BANK * CASES_PER_CYCLE)
        print(f"{n} | {o['cloud']:,.0f} | {o['people']:,.0f} | {o['capex']:,.0f} | {o['total']:,.0f} | {o['reduction']:.0%} | {s:,.0f} | {s - o['total']:,.0f} | {o['total'] / BANKS:,.0f} | {pt:.2f}")
    for n in "ABCDE":
        print(n, {k: round(v) for k, v in option(n)["items"].items()})
    print("\nSensitivity (net value):")  # baseline -50%, reduction -15pt, labor +30%
    for label, bmul, rdelta, lmul in [("base", 1, 0, 1), ("baseline-50%", 0.5, 0, 1), ("reduction-15pt", 1, -0.15, 1), ("labor+30%", 1, 0, 1.3), ("worst", 0.5, -0.15, 1.3)]:
        LABOR = 10_000 * lmul
        out = [f"{n}:{BASELINE * bmul * max(0, option(n)['reduction'] + rdelta) - option(n)['total']:,.0f}" for n in "ABCDE"]
        print(label, " ".join(out))
    LABOR = 10_000
```

</details>
