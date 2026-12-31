# infra — Terraform configuration and architecture diagrams

English | [日本語](./README.ja.md)

Terraform (azurerm/azapi/azuread) applied by `azd provision`. It creates two fictional bank stamps, a federation control plane, private networking, AI, monitoring and evaluation Jobs in one resource group in Azure Japan East. Data is synthetic only; no production payment path is created. To deploy, follow [DEPLOY.md](./DEPLOY.md).

![Overview](../docs/images/01-overview.drawio.svg)

Two diagrams cut across all the files below: [13 Resource dependencies](../docs/images/13-resource-dependencies.drawio.svg) shows the order in which azd and Terraform create resources and why, and [14 Connectivity map](../docs/images/14-connectivity-map.drawio.svg) lists every connection with its path, protocol, identity and role. See [Dependencies and connectivity](#dependencies-and-connectivity).

## Files and corresponding diagrams

| File | Main resources | Diagram |
| --- | --- | --- |
| [main.tf](./main.tf) | Resource group, Log Analytics, App Insights, ACR, VNet (snet-cae/snet-pe), NSG, 7 Private DNS zones, Container Apps environment, Azure Policy (allowed regions, deny Global model deployments; also Data Zone in `in-country` mode) | [01](../docs/images/01-overview.drawio.svg), [04](../docs/images/04-network-security.drawio.svg) |
| [modules/bank_stamp/main.tf](./modules/bank_stamp/main.tf) | Per-bank SQL, Storage (Blob and `runs` Queue), Key Vault and signing key, Private Endpoints, portal, oracle, worker Job, Easy Auth, RBAC and diagnostics | [02](../docs/images/02-bank-stamp.drawio.svg) |
| [federation.tf](./federation.tf) | `module "bank"` (`for_each = var.banks`), federation SQL and portal, monitoring engine, Easy Auth, redirect URIs | [03](../docs/images/03-federation.drawio.svg) |
| [identity.tf](./identity.tf) | UAMIs (bank app/oracle, opt-in bank worker, fed, eval), opt-in SQL admin group, AcrPull and Metrics Publisher, Entra app registration, app roles and assignments | [05](../docs/images/05-identity-access.drawio.svg) |
| [ai.tf](./ai.tf) | AI Services (gpt-6.3-astra on Data Zone Standard; gpt-4.1-mini/gpt-4o on Regional Standard), Private Endpoint, OpenAI User role | [01](../docs/images/01-overview.drawio.svg), [04](../docs/images/04-network-security.drawio.svg) |
| [ai_gateway.tf](./ai_gateway.tf) | Opt-in only: APIM StandardV2 AI gateway (delegated subnet, Gateway private endpoint, Entra token validation, token limit/metrics) and Defender for AI pricing | [01](../docs/images/01-overview.drawio.svg), [04](../docs/images/04-network-security.drawio.svg) (dashed) |
| [agents.tf](./agents.tf) | Opt-in only: Foundry project per bank (hosted A1/A2/A5), agent subnet and network injection, sandbox group per bank, RBAC, Prompt Shields RAI policy | [01](../docs/images/01-overview.drawio.svg) (dashed; sandboxes not drawn, see below) |
| [hosted-agents/azure.yaml](./hosted-agents/azure.yaml) | Opt-in only: per-bank azd template that deploys the three hosted agents with `azd ai agent` | — |
| [tests/opt_in.tftest.hcl](./tests/opt_in.tftest.hcl) | `terraform test` with mocked providers: every opt-in resource is absent by default, and all options together still plan | — |
| [monitoring.tf](./monitoring.tf) | Action Group, six log alerts (cutover-hold/security-denied and the service levels api-slow/api-errors/work-stopped/monitor-silent), Workbook, budget | [06](../docs/images/06-observability-ops.drawio.svg) |
| [ops.tf](./ops.tf) | ops Storage (`eval-results`), evaluation Job, operations Jobs (probe-a/restore-a and monbench, which replays monitoring on a scratch SQL database), GitHub OIDC UAMI and federated credential | [06](../docs/images/06-observability-ops.drawio.svg), [07](../docs/images/07-cicd-deploy.drawio.svg) |
| [variables.tf](./variables.tf), [outputs.tf](./outputs.tf), [main.tfvars.json](./main.tfvars.json) | Inputs (banks, models, budget, OPERATOR_IP, etc.) and outputs passed to azd | — |
| [DEPLOY.md](./DEPLOY.md) | Deployment procedures: settings, local or remote Terraform state, teardown, troubleshooting | — |
| [provider.conf.json](./provider.conf.json) | Backend settings template for opt-in remote Terraform state ([DEPLOY.md section 4](./DEPLOY.md#4-deploy-with-remote-terraform-state)) | — |
| [default_tags.json](./default_tags.json) | Default tags for every deployed Azure resource (see below) | — |

## Default tags

[default_tags.json](./default_tags.json) is the only place that defines the tags applied to every Azure resource this scenario deploys (`owner`, `SecurityControl`, `CostControl`). Edit that file to change them for all resources at once; do not repeat the values in `.tf` files or scripts.

- Terraform reads it into `local.default_tags` in [main.tf](./main.tf). `local.tags` merges the scenario tags (`azd-env-name`, `workload`, `data`) over it, every taggable resource sets `tags = local.tags` or a `merge(local.tags, …)`, and the bank stamp receives it as `var.tags`. The next `azd provision` updates the tags of existing resources.
- `bootstrap` in [tfstate.sh](../scripts/azd/tfstate.sh) adds the same tags when it creates the remote-state resource group and storage account, and merges them into existing ones without removing other tags. The script reads one `"key": "value"` pair per line, so keep the file flat with string values.
- Not tagged: resource types without an ARM `tags` property (role assignments, subnets, diagnostic settings, Container Apps auth configs, APIM APIs and loggers, model deployments, budgets, policy definitions and assignments, Defender pricing), Entra ID objects, and Key Vault keys, whose create request does not update an existing key, so tags would show as drift on every plan.
- [test_infra_tags.py](../tests/test_infra_tags.py) fails when a new resource has no `tags` and is not in its list of untaggable types, or when its tags do not start from `local.tags`.

## Deployment

Deployment procedures are in [DEPLOY.md](./DEPLOY.md), and [deploy.sh](../scripts/azd/deploy.sh) runs them: prerequisites, [all settings in one place](./DEPLOY.md#2-deployment-settings-all-inputs-in-one-place), deployment with [local](./DEPLOY.md#3-deploy-with-local-terraform-state) or opt-in [remote Terraform state](./DEPLOY.md#4-deploy-with-remote-terraform-state) in Azure Blob Storage, the [demo single-user waiver](./DEPLOY.md#24-demo-single-user-waiver-demo-only), teardown and [troubleshooting "already exists"](./DEPLOY.md#71-already-exists-during-azd-provision).

## Where models process data

`MODEL_PROCESSING` in the azd environment decides where the models process requests. Rationale: [ADR-I03](../docs/adr/ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.md#decision).

| Value | Deployments | Default model | Use |
| --- | --- | --- | --- |
| `""` or `apac-datazone` | Data Zone Standard and Regional Standard | `gpt-6.3-astra` | Synthetic data only. Requests may be processed anywhere in the APAC data zone, so HG-RES is not met |
| `in-country` | Regional Standard only; policy denies Data Zone | `gpt-4.1-mini` | Processing stays in the Azure geography of the region |

- Policy denies Global deployments with both values.
- The `data` tag in [default_tags.json](./default_tags.json) is passed to the workers. If it is not `synthetic-only`, every run in data zone mode stops as `BlockedConfiguration`.
- Changing the value on an existing environment adds or deletes model deployments at the next provision.
- The Data Zone default was checked with `terraform test` (mocked providers); no deployment record is kept here yet. It needs quota for Data Zone Standard: 200,000 tokens per minute by default.

## Governance options (opt-in)

Three governance additions are off unless set in the azd environment. They tighten existing controls and never grant authority. Rationale: ADR-I07, ADR-A03.

| azd env | Values | Effect |
| --- | --- | --- |
| `FACTORY_RUNTIME_POLICY` | `""` (off), `default` | Agents enforce the bundled runtime policy: deny, escalate, mask or warn at model and tool boundaries. Preflight blocks runs if the policy is invalid |
| `AI_GATEWAY` | `""` (off), `apim`, then `apim-private` | Creates the APIM StandardV2 gateway and points `AOAI_ENDPOINT` at it. APIM can disable public access only after the private endpoint exists, so provision once with `apim`, then again with `apim-private` |
| `DEFENDER_FOR_AI` | `""` (off), `on` | Enables Defender for AI threat protection. **This is a subscription-wide plan, and `azd down` resets it to Free for the whole subscription.** Use it only in a dedicated subscription |

Set them in the [deployment settings file](./DEPLOY.md#21-settings-file); the second `AI_GATEWAY` provision is in [DEPLOY.md section 5.3](./DEPLOY.md#53-opt-in-follow-up-steps).

- These options have been checked only with `terraform validate`/tflint and local tests. They have not been deployed or measured in this repository, and APIM StandardV2 cost is not included in the budget figures.
- The gateway authenticates callers with Entra tokens from the platform's managed identities only and calls the model with its own managed identity. It logs no request or response bodies, and Content Safety is not configured at the gateway.
- The gateway sees model traffic, not tool calls. Tool calls are governed by the charter and the runtime policy.
- Runtime-policy deny and escalate decisions (`policy.decision` events) feed the existing `security-denied` log alert in [monitoring.tf](./monitoring.tf).

## Agent platform options (opt-in)

These options move where agents run and as whom, without moving who decides: the worker still re-verifies every draft, keeps state and signs evidence. They are off unless set in the azd environment. Rationale: ADR-I08, ADR-I09, [threat model](../docs/threat-model.md).

| azd env | Values | Effect |
| --- | --- | --- |
| `WORKER_IDENTITY` | `""` (off), `split` | Gives each bank worker its own managed identity (queue processing, evidence signing, oracle calls); the portal keeps enqueueing, receipt signing and job start. Both need SQL, so the SQL Entra admin becomes a security group of the two: the deployer must be allowed to create Entra security groups. Per-key signing rights apply in both modes |
| `AGENT_HOST` | `""` (off), `foundry-hosted` | Enables project management on the AI account, creates `proj-<bank>` per bank, injects agent egress into `snet-agents` (same deny-Internet NSG) and grants the worker `Azure AI User` on its own project only. Workers then call hosted A1/A2/A5 |
| `HOSTED_AGENT_PRINCIPALS` | `<bank>:<a1\|a2\|a5>:<client_id>:<principal_id>;…` | After the agents are deployed: model access for each agent, oracle access for that bank's A2 only, and registration as non-human principals |
| `DRILL_HOST` | `""` (off), `aca-sandbox` | Creates a sandbox group per bank (preview) linked to the environment and grants `Container Apps SandboxGroup Data Owner` to that bank's worker only |
| `SANDBOX_DISK_IMAGE` | disk image id | Sandbox disk image built from the pinned app image digest after deploy; preflight blocks runs without it |
| `MODEL_GUARDRAILS` | `""` (off), `prompt-shields` | Blocking RAI policy (jailbreak, indirect attack, harm categories) on every model deployment |

Set them in the [deployment settings file](./DEPLOY.md#21-settings-file). Deploying the hosted agents (one azd environment per bank, from [hosted-agents](./hosted-agents/azure.yaml)), `HOSTED_AGENT_PRINCIPALS` and the sandbox disk image are follow-up steps in [DEPLOY.md section 5.3](./DEPLOY.md#53-opt-in-follow-up-steps).

- Checked with `terraform validate`, tflint and `terraform test` (mocked providers) only. Not deployed or measured in this repository; costs are not in the budget figures.
- **Known gaps before Azure use:**
  - The worker must reach the regional sandbox data plane (`management.<region>.azuredevcompute.io`), which the NSG service-tag allow-list does not provide.
  - Hosted A2 must resolve and reach the bank's internal oracle from `snet-agents` (Container Apps internal DNS is not provided here). If it cannot, the worker still replays every plan on its own oracle.
  - Enabling network injection or project management on an existing AI account may force its replacement.
  - The HG-RES location of hosted-agent session state and of the sandbox data plane is Unknown.
- Changing per-key signing (default) replaces the vault-wide `Key Vault Crypto User` assignment with two key-scoped ones on the next provision.

## Reading the diagrams

Each diagram has color-coded zones, numbered explanations and a legend. Zone colors: GitHub gray; Entra/people purple; Bank-A blue; Bank-B teal; federation orange; shared infrastructure/identity green; monitoring/evaluation yellow; AI magenta; networking gray-blue; guardrails/prohibition red. Each diagram's legend distinguishes process, data, receipt, authentication, AI, telemetry, deployment and denial lines.

### 02 Bank stamp (modules/bank_stamp)

![Bank stamp details](../docs/images/02-bank-stamp.drawio.svg)

### 03 Federation control plane (federation.tf)

![Federation control plane details](../docs/images/03-federation.drawio.svg)

### 04 Network and security (main.tf/ai.tf)

![Network and security](../docs/images/04-network-security.drawio.svg)

### 05 Identity and access (identity.tf)

![Identity and access](../docs/images/05-identity-access.drawio.svg)

### 06 Monitoring, evaluation and operations (monitoring.tf/ops.tf)

![Monitoring, evaluation and operations](../docs/images/06-observability-ops.drawio.svg)

### 07 CI/CD and deployment (GitHub Actions/azd/Terraform)

![CI/CD and deployment](../docs/images/07-cicd-deploy.drawio.svg)

## Dependencies and connectivity

These two diagrams cover all Terraform files and the azd hooks. They are design views drawn from the code, not evidence of a deployment.

### 13 Resource dependencies (azd hooks and all .tf files)

Columns follow the creation order. Thick arrows are explicit `depends_on` or waits, thin arrows are references to another resource's values, and dashed items are opt-in. The numbered notes explain why each ordering exists: policy before model deployments, NSG before the Container Apps environment, DNS links and AcrPull before apps, and the AI private endpoint last. They also cover how module.bank and the federation avoid a dependency cycle, the second provision for opt-ins, and name reuse.

![Resource dependencies and creation order](../docs/images/13-resource-dependencies.drawio.svg)

### 14 Connectivity map (all .tf files)

The map shows who connects to what: external ingress, internal ingress, Private Endpoints with their private DNS zones, and NSG service tags. Bank-A is drawn; Bank-B is identical. The numbered connection table gives each connection's protocol and port, path, identity, authorisation (RBAC or app role) and defining file, including denied paths.

![Connectivity map](../docs/images/14-connectivity-map.drawio.svg)

## Updating diagrams

Diagrams are generated by [tools/gen_diagrams.py](../tools/gen_diagrams.py). Editable draw.io diagrams are embedded in SVGs, so GitHub displays them directly and draw.io (desktop or the VS Code extension) can open them.

```sh
# draw.io CLI (first time only)
brew install --cask drawio
# Regenerate all diagrams in English and Japanese
uv run python tools/gen_diagrams.py
# Regenerate selected diagrams
uv run python tools/gen_diagrams.py 02 04
# Regenerate one language only (en or ja)
uv run python tools/gen_diagrams.py --lang en
```

- English is the default: `docs/images/NN-*.drawio.svg` is English and `docs/images/NN-*.ja.drawio.svg` is its Japanese translation, used by `*.ja.md`. Every label is written as `tr("English", "日本語")` in the generator, so update both languages together.
- When changing Terraform, update the corresponding diagram in the generator in the same change. Regeneration overwrites manual draw.io edits; put changes you want to retain in the generator.
- Diagrams 13 and 14 span all Terraform files. When changing `depends_on`, cross-resource references, NSG rules, Private Endpoints, ingress, identities or role assignments, update them in the same change.
- Diagrams 08–12 are sequence diagrams of use-case communication flows drawn from `src/factory` with the generator's `Seq` helper (see [the diagram list](../docs/README.md#diagrams)). When changing endpoints, identities or stage order in the application, update the matching flow in the same change.
- Icons are Microsoft Azure Architecture Icons (retrieved from [msicons.com](https://msicons.com/)). See [icon attribution and terms](../docs/images/icons/README.md).
