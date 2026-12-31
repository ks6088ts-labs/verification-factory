# Deploying to Azure (azd + Terraform)

English | [日本語](./DEPLOY.ja.md)

This is the single deployment guide for this repository. One script, [deploy.sh](../scripts/azd/deploy.sh), performs the whole deployment: it creates the azd environment, applies the settings, prepares remote Terraform state if chosen, runs `azd up` and checks the result. The same script also removes an environment. This guide covers prerequisites, every setting, the local-state and remote-state procedures, post-deployment steps, teardown and troubleshooting. The architecture and the Terraform files are described in [infra/README.md](./README.md), the order in which the deployment creates resources in [diagram 13](../docs/images/13-resource-dependencies.drawio.svg), and every resulting connection in [diagram 14](../docs/images/14-connectivity-map.drawio.svg); verification and evidence collection after a deployment are in the [validation plan, section 11](../docs/validation.md#11-collect-evidence-from-an-azure-deployment).

**One date names everything.** You set `DEPLOY_DATE` (the date as `YYMMDD`) once per deployment; the script derives the environment name `cap6-YYMMDD` and, for remote state, the dedicated state account from it ([section 2.2](#22-generated-names-and-script-inputs)). Every command in the same shell (plan, deploy, rerun after a failure, teardown) therefore addresses the same environment, and a deployment on another day does not collide with an earlier environment's resources ([section 7.1](#71-already-exists-during-azd-provision)).

These are instructions, not evidence of a deployment performed here; local tests, [the script's stub tests](../tests/test_deploy.py) and `terraform test` do not establish that a deployment succeeds.

**Copilot SDK harness migration:** [company profiles and Agent/Skill definitions](../docs/agent-harness.md) are packaged in the images, and the matching runtime is downloaded and verified during image build, not service startup. Remove legacy `AOAI_DEPLOYMENT`, `BUDGET_MAX_*` and `LLM_TIMEOUT_S`/`LLM_MAX_RETRIES` agent-tuning settings; use profiles instead. Keep endpoint, approved deployments and managed identities in deployment configuration. Update worker and opt-in hosted images together for `factory.hosted/v2`; existing unfinished runs without a trusted snapshot require a new run. No new Azure service is needed, and this migration has not been deployed here.

## Which procedure to use

| | [Local state (section 3)](#3-deploy-with-local-terraform-state) | [Remote state (section 4)](#4-deploy-with-remote-terraform-state) |
| --- | --- | --- |
| Command | `./scripts/azd/deploy.sh local` | `./scripts/azd/deploy.sh remote` |
| Terraform state | `.azure/<env>/infra/terraform.tfstate` on this workstation (untracked) | Blob in an Azure Storage account (azurerm backend, locked with blob leases) |
| Who can later run `azd provision` / `azd down` | Only this workstation | Any operator with `Storage Blob Data Contributor` on the state account and the same `TFSTATE_*` values |
| Extra Azure resources | None | A state account, shared per subscription by default or dedicated to the environment |
| Typical use | Short-lived demo or trial environment | Environment shared by several operators or kept for a long time |

Both use the same [settings](#2-deployment-settings-all-inputs-in-one-place). CI (`terraform init -backend=false`) and `deploy.yml` (`azd deploy` only) are unaffected by the choice. The kit release key (`.azure/<env>/kit-publisher.pem`) stays on the deploying workstation in both modes.

## 1. Prerequisites (once per workstation and tenant)

- Tools: Azure CLI, azd, Terraform, uv, OpenSSL and curl. On macOS also GNU coreutils (`brew install coreutils`), because the hooks use `sha256sum` and `base64 -w0`; `deploy.sh` puts Homebrew's coreutils on `PATH` itself and stops with a message if a tool is missing.
- Azure: permission to create resources, Azure RBAC role assignments and policy definitions in the subscription: **Owner**, or **Contributor** together with **User Access Administrator**. Contributor alone cannot create role assignments or policies, and Role Based Access Control Administrator cannot create policies.
- Entra ID: permission to create app registrations and to grant admin consent: **Cloud Application Administrator** (or Global Administrator).
- Both sets of roles must be active during every deployment and teardown. A temporary activation with Privileged Identity Management (PIM) suffices ([1.1](#11-activate-the-roles-with-pim)).
- `WORKER_IDENTITY=split` also needs permission to create Entra security groups.
- People: **two human accounts** for a governed deployment (three to approve a wave: the CAB quorum is two distinct members), plus a [legacy expert](#legacy-expert-role) who must differ from the requester. A demonstration with only one account can use the [demo single-user waiver](#24-demo-single-user-waiver-demo-only), which is not a governed configuration.

### 1.1 Activate the roles with PIM

Skip this section for roles that are permanently assigned to you. If a role is only *eligible*, activate it before you sign in. Azure roles and Entra roles are separate lists, so activate each one:

1. Open the [Microsoft Entra admin center](https://entra.microsoft.com) → ID Governance → Privileged Identity Management → My roles.
2. Under **Microsoft Entra roles**, activate Cloud Application Administrator ([Microsoft's steps](https://learn.microsoft.com/en-us/entra/id-governance/privileged-identity-management/pim-how-to-activate-role)).
3. Under **Azure resources**, activate Owner (or both Contributor and User Access Administrator) on the subscription you deploy to ([Microsoft's steps](https://learn.microsoft.com/en-us/entra/id-governance/privileged-identity-management/pim-resource-roles-activate-your-roles)).
4. Choose a duration that covers the deployment and the [admin consent](#51-admin-consent-for-browser-login-once-per-environment) after it. If your organisation requires approval, wait until each role is listed as active.
5. Sign in **after** the activation ([1.2](#12-sign-in)). If Azure CLI was already signed in, run `az logout` first: a token issued before the activation may lack the role or be rejected with `401` ([7.2](#72-other-known-errors)).

Deactivate both roles in My roles when the deployment and the consent are finished. Activate them again before you redeploy or [tear down](#6-tear-down).

### 1.2 Sign in

Sign in once per workstation (repeat when the token expires or after a role activation), from the repository root:

```bash
az login
az account show --query "{subscription:name, id:id, user:user.name}" -o table
azd config set auth.useAzCliAuth true
uv sync --frozen
```

`az login --tenant <tenant-id>` chooses a tenant, and `az account set --subscription <subscription-id>` the subscription to deploy to. `auth.useAzCliAuth` is a global azd setting that reuses the Azure CLI sign-in; `azd auth login` also works. The script stops if either CLI is not signed in.

Some manual command blocks later in this guide contain `#` comments. Before pasting them into zsh, run `setopt interactivecomments`. The commands that run `deploy.sh` need nothing extra.

## 2. Deployment settings (all inputs in one place)

All inputs to a deployment end up as azd environment values of the environment (`.azure/<env>/.env`). [main.tfvars.json](./main.tfvars.json) passes them to Terraform, and the hooks in [azure.yaml](../azure.yaml) read them. `deploy.sh` is the only place that sets them; you give it settings as environment variables or in one settings file. Terraform variables that are not azd values (for example `budget_amount`, `banks`, `models`, `egress_lockdown`) keep their defaults in [variables.tf](./variables.tf).

### 2.1 Settings file

Without any settings, `deploy.sh` deploys a one-account demo (`DEMO_SINGLE_USER=on`) with every optional feature off. To change anything, write the settings to one file and pass it with `--settings`. The file lists every setting with its default; `.azure/` is git-ignored, so the file stays local. Edit the values after creating it.

```bash
cat > .azure/deploy.env <<'EOF'
# People and segregation of duties
# "on" = one account holds every human role (demo only, waives SoD); "" = governed
DEMO_SINGLE_USER=on
# human #1: requester, operator, PMO; empty = the signed-in user
REQUESTER_UPN=
# human #2 (governed: required, must differ): CAB, in-bank auditor, SimPermit issuer
APPROVER_UPN=
# human #3 (governed: optional, must differ): second CAB member, needed to approve a wave
CAB_MEMBER_UPN=
# legacy expert (governed: must differ from #1; empty = every run stops after A1): reviews A1 catalogues in every bank
LEGACY_EXPERT_UPN=
# Network
# empty = private endpoints only; or your IPv4 for data-plane firewalls
OPERATOR_IP=
# Where models process data: "" | apac-datazone  -- newer models, APAC data zone, synthetic data only;  in-country -- Regional Standard only
MODEL_PROCESSING=
# Governance options: tighten-only, off when empty
# "" | default
FACTORY_RUNTIME_POLICY=
# "" | apim (first provision), then apim-private (section 5.3)
AI_GATEWAY=
# "" | on  -- subscription-wide plan; azd down resets the whole subscription to Free
DEFENDER_FOR_AI=
# "" | prompt-shields
MODEL_GUARDRAILS=
# Agent platform options: off when empty
# "" | split  -- needs permission to create Entra security groups
WORKER_IDENTITY=
# "" | foundry-hosted  -- hosted agents are deployed afterwards (section 5.3)
AGENT_HOST=
# "" | aca-sandbox  -- runs need SANDBOX_DISK_IMAGE, set after deploy (section 5.3)
DRILL_HOST=
# Remote state only (deploy.sh remote)
# "" = shared state account per subscription | on = account dedicated to this environment
TFSTATE_DEDICATED=
EOF
```

A governed deployment, for example, sets `DEMO_SINGLE_USER=` and fills in `APPROVER_UPN`, `CAB_MEMBER_UPN` and `LEGACY_EXPERT_UPN`. Without a file, a setting can also be given as an environment variable, for example `AI_GATEWAY=apim ./scripts/azd/deploy.sh local`; when a file is passed, its values take precedence for the names it contains.

How the script applies settings:

- A **new** environment gets every setting: the given value, otherwise the default above.
- An **existing** environment (a rerun, or a later change) gets only the settings that are given, in the file or on the command line; other values stay as they are. Pass the same file on every run so that the file remains the single source of the environment's settings.
- The `preprovision` hook enforces the rules: without the waiver it refuses identical UPNs and a `LEGACY_EXPERT_UPN` equal to `REQUESTER_UPN`. It only warns when `APPROVER_UPN`, `CAB_MEMBER_UPN` or `LEGACY_EXPERT_UPN` is empty, so such a deployment has no approver, or no expert and therefore no run that passes A1, until you set one and deploy again.

#### Legacy expert role

The application pauses every new run after A1, including baseline, until a human `Bank.<bank>.LegacyExpert` reviews the catalogue's fixed digest/state version. [identity.tf](./identity.tf) defines this **User-only** app role and assigns it in every bank to `LEGACY_EXPERT_UPN`, and to nobody else. Without the waiver the expert must differ from the requester (`preprovision`, a Terraform variable validation and the application, which refuses a review of one's own run as `SelfApproval`). Use the setting only for a separately approved human expert; do not assign the role to a managed identity/agent, infer it from Operator/Auditor, or bypass the gate. With `DEMO_SINGLE_USER=on`, `preprovision` fills an empty value with the requester and the application audits that review as `SoDWaivedDemo`, which is not an independent expert review.

The expert records `Approved`/`Returned` with reasons/corrections; the operator, not the expert or MCP bridge, resumes with a valid distinct-issuer SimPermit. Changed source/profile requires a new run. Locally, fabricated user `expert` exercises the human role. On 2026-12-12 the gate was deployed to a reference environment with the demo waiver: the signed-in user held the role, and `cloud_e2e.py` observed every run pause at `CatalogReviewRequired`, the review (HTTP 201) and the resumption. A review by a separate, independently approved expert has not been performed. Azure captures before 2026-12-12 predate this gate.

### 2.2 Generated names and script inputs

`DEPLOY_DATE` is the only date value. If it is not set, the script reads `date +%y%m%d` once; export it yourself so that later commands in the same shell, and a rerun after midnight, reuse it.

One date gives one environment. A run with the same date on the same workstation continues that environment instead of creating another. For a second environment on the same day, or when several people deploy to one subscription on the same day, set `ENV_NAME` as well, for example `ENV_NAME=cap6-261108b` (at most 15 characters).

| Name | Derived from | Example (`DEPLOY_DATE=261108`) |
| --- | --- | --- |
| azd environment `ENV_NAME` | `cap6-` + `DEPLOY_DATE` | `cap6-261108` (resource group `rg-cap6-261108`) |
| State blob `TFSTATE_KEY` (remote) | `ama-capstone.<ENV_NAME>.tfstate` | `ama-capstone.cap6-261108.tfstate` |
| Dedicated state account (remote, `TFSTATE_DEDICATED=on`) | `sttfstate` + `DEPLOY_DATE` + 8 hex digits of SHA-256 of `<subscription>/<ENV_NAME>`, because account names are globally unique | `sttfstate261108` + 8 hex digits |
| Its resource group | `rg-tfstate-<ENV_NAME>` | `rg-tfstate-cap6-261108` |

Other script inputs, all optional:

| Input | Default | Use |
| --- | --- | --- |
| `ENV_NAME` | Derived from `DEPLOY_DATE` | Address an environment by name instead, for example one created earlier. 2-15 lowercase letters, digits and single hyphens, starting with a letter: `ca-<env>-bank-a-portal` is limited to 32 characters |
| `AZURE_LOCATION` | `japaneast` | Region of a new environment |
| `AZURE_SUBSCRIPTION_ID` | The Azure CLI subscription | Subscription of a new environment. An existing environment must match the Azure CLI subscription |
| `TFSTATE_KEY` | `ama-capstone.<ENV_NAME>.tfstate` | State blob name, before the first remote deployment only |
| `--preview` | Off | Plan only: run the `preprovision` hook and `azd provision --preview`, then stop |
| `--settings FILE` | None | Read the settings in [2.1](#21-settings-file) |

### 2.3 Reference: all azd environment values

| azd environment value | Set by | Values (default) | Effect | Details |
| --- | --- | --- | --- | --- |
| `REQUESTER_UPN` | You ([2.1](#21-settings-file)); `preprovision` fills in the signed-in user if empty | UPN | Human #1: bank operator and federation PMO (requester) | [2.4](#24-demo-single-user-waiver-demo-only) |
| `APPROVER_UPN` | You | UPN (`""` warns) | Human #2: CAB member, in-bank auditor, resilience lead issuing SimPermits. Must differ from the requester unless the waiver is on | [2.4](#24-demo-single-user-waiver-demo-only) |
| `CAB_MEMBER_UPN` | You | UPN (`""` warns) | Human #3: second CAB member; wave approval needs two distinct CAB members | [2.4](#24-demo-single-user-waiver-demo-only) |
| `LEGACY_EXPERT_UPN` | You; with the waiver `preprovision` fills in the requester if empty | UPN (`""` warns) | Legacy expert: `Bank.<bank>.LegacyExpert` in every bank, reviews each run's A1 catalogue before A2. Must differ from the requester unless the waiver is on; empty = every run stops at `CatalogReviewRequired` | [Legacy expert role](#legacy-expert-role) |
| `DEMO_SINGLE_USER` | You | `""`, `on` (`deploy.sh` default `on`) | Demo-only waiver of human segregation of duties; loosens a control | [2.4](#24-demo-single-user-waiver-demo-only) |
| `OPERATOR_IP` | You; `preprovision` sets `""` | `""` or IPv4 | Deployer IPv4 for data-plane firewalls. `""` = private endpoints only (organisational policy may force this anyway). Not applied to the state account | — |
| `MODEL_PROCESSING` | You | `""`, `apac-datazone`, `in-country` | Where models process requests. Empty = APAC data zone with `gpt-6.3-astra`, for synthetic data only; `in-country` = Regional Standard with `gpt-4.1-mini` | [Where models process data](./README.md#where-models-process-data) |
| `FACTORY_RUNTIME_POLICY` | You | `""`, `default` | Agents enforce the bundled runtime policy | [Governance options](./README.md#governance-options-opt-in) |
| `AI_GATEWAY` | You | `""`, `apim`, then `apim-private` | APIM StandardV2 gateway in front of the model endpoint | [Governance options](./README.md#governance-options-opt-in), [5.3](#53-opt-in-follow-up-steps) |
| `DEFENDER_FOR_AI` | You | `""`, `on` | **Subscription-wide** Defender for AI plan; `azd down` resets it to Free for the whole subscription | [Governance options](./README.md#governance-options-opt-in) |
| `MODEL_GUARDRAILS` | You | `""`, `prompt-shields` | Blocking RAI policy on every model deployment | [Agent platform options](./README.md#agent-platform-options-opt-in) |
| `WORKER_IDENTITY` | You | `""`, `split` | Separate managed identity per bank worker | [Agent platform options](./README.md#agent-platform-options-opt-in) |
| `AGENT_HOST` | You | `""`, `foundry-hosted` | Foundry project per bank; workers call hosted A1/A2/A5 | [Agent platform options](./README.md#agent-platform-options-opt-in), [5.3](#53-opt-in-follow-up-steps) |
| `HOSTED_AGENT_PRINCIPALS` | You, after the hosted agents exist | `<bank>:<a1\|a2\|a5>:<client_id>:<principal_id>;…` | Model and oracle access for the hosted agents | [5.3](#53-opt-in-follow-up-steps) |
| `DRILL_HOST` | You | `""`, `aca-sandbox` | Sandbox group per bank (preview) | [Agent platform options](./README.md#agent-platform-options-opt-in), [5.3](#53-opt-in-follow-up-steps) |
| `SANDBOX_DISK_IMAGE` | You, after deploy | Disk image id | Sandbox disk image; preflight blocks runs without it | [5.3](#53-opt-in-follow-up-steps) |
| `GITHUB_REPO` | `preprovision` from `git remote origin`, or you | `owner/repo` | GitHub Actions OIDC federated credential; `""` = none | — |
| `TFSTATE_STORAGE_ACCOUNT` | `deploy.sh` (dedicated, [2.2](#22-generated-names-and-script-inputs)) or `bootstrap` | `sttfstate` + 12 hex digits derived from the subscription | Opt-in switch for remote state and the state account | [4](#4-deploy-with-remote-terraform-state) |
| `TFSTATE_RESOURCE_GROUP` | `deploy.sh` (dedicated) or `bootstrap` | `rg-tfstate-migration-resilience-factory` | Resource group of the state account | [4](#4-deploy-with-remote-terraform-state) |
| `TFSTATE_CONTAINER` | `bootstrap` / `sync` | `tfstate` | Container for Terraform state | [4](#4-deploy-with-remote-terraform-state) |
| `TFSTATE_KEY` | `deploy.sh`, or `bootstrap` / `sync` | `deploy.sh`: `ama-capstone.<ENV_NAME>.tfstate`; otherwise `<AZURE_ENV_NAME>.tfstate` | Blob name of this environment's state; must be unique in the container and must not change after the first remote provision | [4.5](#45-using-an-existing-state-account-and-state-keys) |
| `TFSTATE_SUBSCRIPTION_ID` | `bootstrap` / `sync` | `AZURE_SUBSCRIPTION_ID` | Subscription of the state account | [4](#4-deploy-with-remote-terraform-state) |
| `TFSTATE_LOCATION` | You (optional, set with `azd env set` before deploying) | `AZURE_LOCATION` (`japaneast` if unset) | Region, used only when `bootstrap` creates resources | [4](#4-deploy-with-remote-terraform-state) |
| `AZURE_ENV_NAME`, `AZURE_LOCATION`, `AZURE_SUBSCRIPTION_ID` | `deploy.sh` through `azd env new` | — | Environment name, region and subscription. Resource names derive from them | [2.2](#22-generated-names-and-script-inputs), [7.1](#71-already-exists-during-azd-provision) |
| `KIT_PUBLISHER_KID`, `KIT_PUBLISHER_PUBLIC_KEY_B64` | `preprovision` | — | Kit release key id and pinned public key, from `.azure/<env>/kit-publisher.pem` | [4.7](#47-limitations-of-remote-state) |
| `SERVICE_APP_IMAGE_NAME`, `SERVICE_ORACLE_IMAGE_NAME` | `preprovision` (`""`), then `azd deploy` | — | Deployed images | — |
| Terraform outputs (`AZURE_RESOURCE_GROUP`, `*_PORTAL_URL`, `*_JOB`, …) | azd after provision | — | Read by hooks, scripts and the commands in section 5 | — |

"You" means the [settings file](#21-settings-file) or a variable given to `deploy.sh`; `deploy.sh` also passes `GITHUB_REPO`, `HOSTED_AGENT_PRINCIPALS` and `SANDBOX_DISK_IMAGE` through when they are given. Nothing secret is written to the azd environment.

### 2.4 Demo single-user waiver (demo only)

`DEMO_SINGLE_USER=on` exists for demonstrations where only one human account is available. Unlike the other options, it **loosens** a control: segregation of duties between humans. Without it, `preprovision` and Terraform refuse identical `REQUESTER_UPN`, `APPROVER_UPN` and `CAB_MEMBER_UPN`, and a `LEGACY_EXPERT_UPN` equal to `REQUESTER_UPN`. `deploy.sh` turns it on by default so that it runs with one account; set `DEMO_SINGLE_USER=` and different UPNs in the [settings file](#21-settings-file) for a governed deployment.

| Layer | Effect when `on` |
| --- | --- |
| `preprovision` | Accepts identical UPNs; fills empty `APPROVER_UPN`/`CAB_MEMBER_UPN`/`LEGACY_EXPERT_UPN` with `REQUESTER_UPN` and prints a warning |
| Terraform | Gives the one person every human role set, skipping duplicate (user, role) assignments; sets `FACTORY_DEMO_SINGLE_USER=true` on the apps and jobs |
| Applications | A SimPermit issued by the run requester, a catalogue review of one's own run, a review of one's own evidence and a decision on one's own snapshot are allowed and audited as `SoDWaivedDemo` (outcome `waived`). New snapshots freeze `cab_quorum: 1` and `sod_waiver: SoDWaivedDemo` in their digest. Every page shows a demo banner |

- Unchanged: agents and managed identities still cannot approve, accept or record decisions; the oracle still decides results; permits keep their scope, expiry and production-target checks.
- The evaluation harness removes `FACTORY_DEMO_SINGLE_USER`, so `factory eval` keeps measuring the strict segregation of duties. Cloud E2E checks that expect `PermitSelfIssued` or `SelfApproval` refusals do not hold in this mode.
- Results from a demo environment are not evidence of segregation of duties or of a CAB quorum. Turn it off with `azd env set DEMO_SINGLE_USER ""` and different UPNs, then `azd provision`.
- Checked with `terraform test` (mocked providers), shellcheck and local tests, and in use in the reference environments on Azure since 2026-12-12 ([results](../docs/validation.md#9-results-and-completion-decisions)).

## 3. Deploy with local Terraform state

Run from the repository root after [section 1](#1-prerequisites-once-per-workstation-and-tenant). The first line is the only place where the time value is set; the optional second line shows the plan, and the third deploys the same environment:

```bash
export DEPLOY_DATE="$(date +%y%m%d)"
./scripts/azd/deploy.sh local --preview
./scripts/azd/deploy.sh local
```

Add `--settings .azure/deploy.env` to both commands to use the [settings file](#21-settings-file). The script then:

1. Checks the tools, that Azure CLI and azd are signed in, and that Microsoft Graph accepts the Azure CLI token, which Terraform's `azuread` provider reuses.
2. Derives `ENV_NAME` from `DEPLOY_DATE` and creates the azd environment with `azd env new` (or selects it if it exists, after checking that its subscription is the Azure CLI subscription). It stops if the environment already uses remote state.
3. Applies the [settings](#21-settings-file) and prints the resulting values.
4. With `--preview`: runs the `preprovision` hook (`azd provision --preview` runs no hooks) and `azd provision --preview`, then stops. Without it: runs `azd up`, which provisions the infrastructure with Terraform, builds the app and oracle images in ACR and deploys them through the hooks. `preprovision` generates the kit release key in `.azure/<env>/` (untracked), `predeploy` signs the kit and `postdeploy` deploys the same images to the other apps and Jobs. The first `azd up` of an environment provisions before any image exists, so settings that need the real image (the federation monitor's `/readyz` liveness probe) are missing at that point; the script therefore runs `azd provision` once more after the first deployment. A later rerun does not repeat it.
5. Checks that the local Terraform state tracks resources and that each portal's `/healthz` returns `200` (retrying for about two minutes), then prints the environment name and next steps.

If the script stops, fix the cause and rerun the same command in the same shell: `DEPLOY_DATE` selects the same environment, and only the settings you give are changed. In a new shell, or on a later day, `export DEPLOY_DATE=<value printed by the script>` first. Continue with [section 5](#5-after-deployment).

Keep `.azure/<env>/`: it holds the only copy of the Terraform state and the kit release key. To continue from another workstation later, either [move the environment to remote state](#44-moving-an-existing-environment-to-or-from-remote-state) or [continue validation only](#54-continue-validation-only-from-another-workstation).

## 4. Deploy with remote Terraform state

### 4.1 How it works

An azd environment opts in to the [azurerm backend](https://developer.hashicorp.com/terraform/language/backend/azurerm) in Azure Blob Storage by setting `TFSTATE_STORAGE_ACCOUNT`. The backend locks the state with blob leases and lets operators continue from another workstation. Environments that do not opt in keep local state.

- [provider.conf.json](./provider.conf.json) is the backend settings template. azd reads it only when an `infra/*.tf` file declares `backend "azurerm"`, substitutes azd environment values and passes the result to `terraform init --backend-config` ([azd documentation](https://learn.microsoft.com/azure/developer/azure-developer-cli/use-terraform-for-azd#enable-remote-state)). Each azd environment uses the blob named by `TFSTATE_KEY` (default `<AZURE_ENV_NAME>.tfstate`) in one shared container. The template applies the same defaults as `sync` for `TFSTATE_CONTAINER` (`tfstate`), `TFSTATE_KEY` and `TFSTATE_SUBSCRIPTION_ID` (`AZURE_SUBSCRIPTION_ID`). Commands that skip hooks therefore do not pass empty values to `terraform init` when `sync` has not yet stored them.
- `infra/backend.tf` is generated and gitignored. `sync` in [tfstate.sh](../scripts/azd/tfstate.sh), run by the `preprovision` and `predown` hooks, writes it when the selected environment sets `TFSTATE_STORAGE_ACCOUNT` and removes it otherwise, so environments in one checkout can use different modes. It also discards the cached backend settings in `.azure/<env>/infra/.terraform/` when they no longer match; that file holds no resource state.
- Do not write backend settings into `backend.tf` by hand. `sync` overwrites or deletes the file before every `azd provision` and `azd down`, the file is not committed, and values passed with `--backend-config` override values in the block. A hard-coded `key` would also make every azd environment share one state. Azure CLI authentication (`use_cli`) is the azurerm backend default, so it is not set.
- Provisioning stops if an opted-in environment still has local state that tracks resources, so Terraform never plans against an empty remote state.
- Remote `sync` also checks Blob listing with Azure CLI Entra ID authentication before reporting readiness. `bootstrap` checks it before reporting success, and `migrate` / `pull-local` check it before Terraform initialization. Local `sync` makes no Azure calls.

`tfstate.sh` subcommands: `bootstrap` (create or harden the state account and opt this environment in), `sync` (write or remove `infra/backend.tf`; run by the hooks), `migrate` (push existing local state to the remote backend) and `pull-local` (copy remote state back and opt out).

### 4.2 New deployment

Run from the repository root after [section 1](#1-prerequisites-once-per-workstation-and-tenant). As in section 3, the first line is the only place where the time value is set:

```bash
export DEPLOY_DATE="$(date +%y%m%d)"
./scripts/azd/deploy.sh remote --preview
./scripts/azd/deploy.sh remote
```

Add `--settings .azure/deploy.env` to both commands to use the [settings file](#21-settings-file); set `TFSTATE_DEDICATED=on` there to give the environment its own state account instead of the shared one. `--preview` already creates the state account, because the plan needs the backend. The script performs these steps and stops at the first failed check; [section 4.6](#46-backend-access-checks-and-403-troubleshooting) covers access errors.

1. **Checks** the tools, the Azure CLI and azd sign-in and Microsoft Graph access, as in section 3.
2. **Creates or selects the environment** named from `DEPLOY_DATE`, as in section 3. It stops if an existing environment was provisioned with local state; move it with [`migrate`](#44-moving-an-existing-environment-to-or-from-remote-state) instead.
3. **Chooses the state location** for an environment that has not opted in yet: `TFSTATE_KEY=ama-capstone.<ENV_NAME>.tfstate`, and with `TFSTATE_DEDICATED=on` the dedicated account and resource group named in [2.2](#22-generated-names-and-script-inputs). Without it, `bootstrap` uses the shared account.
4. **Bootstraps the backend** with `./scripts/azd/tfstate.sh bootstrap` and checks that `TFSTATE_STORAGE_ACCOUNT` is set and `infra/backend.tf` was generated. It never runs `migrate` for a new environment.

   `bootstrap` uses Azure CLI and is idempotent, so a rerun is safe. It creates a dedicated resource group and a StorageV2 account with shared-key access disabled (Entra ID only), TLS 1.2, HTTPS only, no anonymous blob access, blob versioning, 30-day blob and container soft delete, and a `CanNotDelete` lock. It creates the `tfstate` container and the `migration-resilience-factory` container for [azd remote environments](#43-operating-from-another-workstation), grants the signed-in user `Storage Blob Data Contributor` on the account (this needs permission to create role assignments) and checks Blob access before setting the `TFSTATE_*` values and generating `infra/backend.tf`. No manual upload of an empty state blob is needed: Terraform creates it when it saves state.

   **New state accounts request public network access with all source IPs allowed**, regardless of `OPERATOR_IP`. This permits network connectivity, not anonymous access: an Entra identity with the appropriate Blob data role is still required. `bootstrap` re-reads the new account's effective public access and firewall default action and stops if they are not `Enabled` / `Allow`, for example because Azure Policy changed them; if organizational policy blocks it, stop and arrange approved access with your administrator. On an existing account, `bootstrap` re-applies the hardening settings but does not change public access, firewall defaults or IP/VNet rules, and does not add `OPERATOR_IP`. Existing private state accounts can be used from a network that reaches their Private Endpoint. It also prints optional `azd config set state.remote...` lines, covered in [section 4.3](#43-operating-from-another-workstation).
5. **Applies the settings** and prints the resulting values, including `TFSTATE_*`.
6. **Plans or deploys.** With `--preview`, it runs the `preprovision` hook, which runs `sync` for this environment, and `azd provision --preview`, then stops; for a new environment the plan should only create resources. Without it, it runs `azd up` and, for the first deployment, `azd provision` once more, as in section 3.
7. **Verifies** that the state blob exists, without reading its contents, and that each portal's `/healthz` returns `200`. Blob existence does not prove application health or acceptance; continue with [section 5](#5-after-deployment).

As in section 3, rerun the same command in the same shell after fixing a failure. Do not change `TFSTATE_KEY` after provisioning or hand-edit the generated `infra/backend.tf`.

### 4.3 Operating from another workstation

Another operator needs `Storage Blob Data Contributor` on the state account, an `az login` session, the same azd environment values and a copy of the kit release key.

1. Someone allowed to create role assignments grants the role (run in the original environment, replace the UPN):

   ```bash
   az role assignment create --assignee "<operator-upn>" --role "Storage Blob Data Contributor" \
     --scope "$(az storage account show --subscription "$(azd env get-value TFSTATE_SUBSCRIPTION_ID)" \
       -g "$(azd env get-value TFSTATE_RESOURCE_GROUP)" -n "$(azd env get-value TFSTATE_STORAGE_ACCOUNT)" --query id -o tsv)"
   ```

2. Copy `.azure/<env>/kit-publisher.pem` out of band to the same path on the other workstation and run `chmod 600` on it. If the file is missing while the environment already pins a public key, `preprovision` stops instead of rotating the key.

3. Restore the azd environment values in one of two ways:
   - **azd remote environments (recommended).** This shares `.env` and `config.json` through the state account. It is a global azd setting that affects every azd project on the workstation; the container defaults to the azd project name. Configure it on both workstations ([azd documentation](https://learn.microsoft.com/azure/developer/azure-developer-cli/remote-environments-support)):

     ```bash
     azd config set state.remote.backend AzureBlobStorage
     azd config set state.remote.config.accountName "<TFSTATE_STORAGE_ACCOUNT>"
     # copies a remote environment that does not exist locally
     azd env select "<env>"
     ```

   - **By hand.** Run `azd env new <env> --location japaneast --subscription <subscription-id>`, then set the same `TFSTATE_*` values and apply the same [settings file](#21-settings-file) as the original environment (compare with `azd env get-values` there). Different values would change the deployment on the next provision.

4. Prepare the backend and review before changing anything:

   ```bash
   ./scripts/azd/tfstate.sh sync
   sh ./scripts/azd/preprovision.sh
   azd provision --preview
   ```

   Check: the plan shows no unexpected changes.

### 4.4 Moving an existing environment to or from remote state

To move an environment that was provisioned with local state, run this on the workstation that has `.azure/<env>/`. `ENV_NAME` is still set in the shell you deployed from; in a new shell, set it first to a name shown by `azd env list` (for example `ENV_NAME=cap6-261108`).

```bash
azd env select "${ENV_NAME:?set ENV_NAME to a name from azd env list}"
# create or reuse the state account and opt this environment in
./scripts/azd/tfstate.sh bootstrap
# push the existing local state
./scripts/azd/tfstate.sh migrate
sh ./scripts/azd/preprovision.sh && azd provision --preview
```

`migrate` pushes `.azure/<env>/infra/terraform.tfstate` only when the remote blob tracks no resources, checks the lineage and resource count, and renames the local file to `terraform.tfstate.migrated`. Delete that copy after `azd provision --preview` shows no unexpected changes. Set `TFSTATE_KEY` with `azd env set` before `bootstrap` if you do not want the default key.

To opt out, `pull-local` copies the remote state back to local state, clears `TFSTATE_STORAGE_ACCOUNT` and leaves the remote blob in place:

```bash
./scripts/azd/tfstate.sh pull-local
```

### 4.5 Using an existing state account and state keys

To use a state account that already exists, for example one shared with other Terraform projects, set the values instead of running `bootstrap` and grant yourself `Storage Blob Data Contributor` on the account. When `TFSTATE_CONTAINER`, `TFSTATE_KEY` or `TFSTATE_SUBSCRIPTION_ID` is empty, `sync` sets its default.

```bash
azd env set TFSTATE_STORAGE_ACCOUNT "<account>"
# required by tfstate.sh
azd env set TFSTATE_RESOURCE_GROUP "<resource-group-of-the-account>"
azd env set TFSTATE_CONTAINER "<container>"
# optional; default <AZURE_ENV_NAME>.tfstate
azd env set TFSTATE_KEY "ama-capstone.$(azd env get-value AZURE_ENV_NAME).tfstate"
# or migrate if this environment already has local state
./scripts/azd/tfstate.sh sync
```

Choose a key that no other Terraform root or azd environment uses in the same container: two configurations that write one key overwrite each other's state. A key consists of letters, digits, `.`, `_` and `-`, optionally in `/`-separated segments. Set `TFSTATE_KEY` before the first remote provision. Changing it later points Terraform at a different, possibly empty state, and Terraform would then plan to recreate every resource. To rename the key, run `pull-local`, change `TFSTATE_KEY`, set `TFSTATE_STORAGE_ACCOUNT` again and run `migrate`.

### 4.6 Backend access checks and 403 troubleshooting

Management-plane success does not prove Blob data-plane connectivity: an account, container or role assignment can be created through ARM while Terraform's Blob requests are denied. The access check lists at most one blob using `--auth-mode login`, requests only the result count, and does not print Blob names or state contents. It proves listing access only, not state writes, blob leases or successful provisioning.

- For a new account, an effective setting other than `Enabled` / `Allow` stops bootstrap with an administrator-action message. The script does not modify policy, create exemptions or repeatedly force network settings.
- A failed Blob check preserves the CLI error and stops before the subsequent Terraform operation. Check Azure CLI sign-in, `Storage Blob Data Contributor`, public access, firewall rules, and Private Endpoint routing/DNS. Disabled public access is not fixed by `defaultAction=Allow`, waiting for RBAC or enabling Shared Key. See [Microsoft's 403 troubleshooting guide](https://learn.microsoft.com/en-us/troubleshoot/azure/azure-storage/blobs/authentication/storage-troubleshoot-403-errors).
- Only when bootstrap has just granted a new data role, `AuthorizationPermissionMismatch` is retried up to six total attempts, with 10 seconds between attempts. Network failures and other authentication errors are not retried. A role that takes longer to propagate requires another bootstrap after access has been verified.
- A failed bootstrap may leave created resources in place; it does not automatically delete them or migrate state. Do not rerun `migrate` or delete state after a successful migration just to resolve a network error.
- Existing accounts retain their network settings. If organizational policy disables public access, an administrator-approved policy change or an approved private access route is needed. This code change alone does not restore an existing disabled account.

### 4.7 Limitations of remote state

- The state contains secrets, including the Entra application password used by Easy Auth. Anyone with blob read access to the account can read them; grant the data role only to operators who may provision the environment.
- The kit release key (`.azure/<env>/kit-publisher.pem`) is not shared. Copy it out of band ([section 4.3](#43-operating-from-another-workstation)). If the file is missing while the environment already pins a public key, `preprovision` stops instead of rotating the key.
- Organisational Azure Policy can force storage accounts to private access. In that case, run Terraform from a network that reaches a private endpoint for the account.
- `azd env refresh` and `azd provision --preview` run Terraform without running hooks, so they use whichever `infra/backend.tf` the last `sync` left, possibly for another environment. After switching environments or creating a new one, run `./scripts/azd/tfstate.sh sync` (or the `preprovision` hook) first.
- Access checks use the Azure CLI principal. If Terraform uses different credentials (for example `ARM_CLIENT_ID` with a client secret or managed identity), CLI listing success does not establish that principal's permissions.
- The updated network defaults and access checks are validated locally by [CLI-stub regression tests](../tests/test_tfstate.py). On 2026-12-05, `deploy.sh remote` with the shared state account (public access `Enabled`/`Allow`) and the demo single-user settings provisioned a reference environment (the second provision of section 3, step 4, was then run by hand): 208 resources in the state blob, every portal `/healthz` `200` and no changes in a later `azd provision --preview`. That shows that the backend works on that account; it is not evidence of application acceptance, and a state account reachable only through a Private Endpoint has not been tried. Read-only Azure diagnosis confirmed a policy-modified account with public access disabled, no Private Endpoint and denied Blob listing; that failure is not evidence of a successful remote backend deployment.

## 5. After deployment

### 5.1 Admin consent for browser login (once per environment)

Portal login requests Microsoft Graph `openid profile email User.Read`. Where user consent is restricted, "Need admin approval" blocks login. Azure CLI is preauthorized, so `cloud_e2e.py` works without that consent. The consent covers every user of the tenant, but only this environment's app registration (`app-<env>-factory`). An administrator must therefore grant it once for each environment:

1. Activate Cloud Application Administrator (or Global Administrator) under Microsoft Entra roles ([1.1](#11-activate-the-roles-with-pim)). No activation is needed for a permanent assignment, or if the role is still active from the deployment.
2. Create the consent with the commands below (replace the tenant). The first two refresh the role in the token and select the subscription again; skip them if you signed in after the activation.
3. Deactivate the PIM roles afterward.

```bash
az logout && az login --tenant "<tenant>.onmicrosoft.com"
az account set --subscription "$(azd env get-value AZURE_SUBSCRIPTION_ID)"
SP=$(az ad sp show --id "$(azd env get-value FACTORY_APP_CLIENT_ID)" --query id -o tsv)
# Microsoft Graph
GRAPH=$(az ad sp show --id 00000003-0000-0000-c000-000000000000 --query id -o tsv)
az rest --method POST --url https://graph.microsoft.com/v1.0/oauth2PermissionGrants \
  --body "{\"clientId\":\"$SP\",\"consentType\":\"AllPrincipals\",\"resourceId\":\"$GRAPH\",\"scope\":\"openid profile email User.Read\"}"
# expect AllPrincipals / openid profile email User.Read
az rest --method GET --url "https://graph.microsoft.com/v1.0/oauth2PermissionGrants?\$filter=clientId eq '$SP'" \
  --query "value[].{type:consentType,scope:scope}"
```

Without the role, this fails `Authorization_RequestDenied` (Insufficient privileges). Alternatively use Enterprise applications → app → Permissions → Grant admin consent. If `AADSTS50105` follows consent, the user lacks an app-role assignment; check `REQUESTER_UPN`/`APPROVER_UPN`.

### 5.2 Health check and verification

`deploy.sh` already checked the portals once. To check again later (the commands use the selected azd environment):

```bash
for v in BANK_A_PORTAL_URL BANK_B_PORTAL_URL FED_PORTAL_URL; do
  curl -s -o /dev/null -w "$v %{http_code}\n" "$(azd env get-value "$v")/healthz"
done
```

Expect `200` for each portal, then open the URLs printed by `postdeploy`. A healthy response is not acceptance. End-to-end verification and evidence collection (`evidence_run.py`, `cloud_e2e.py`, evaluation, probe and restore Jobs) are in the [validation plan, section 11](../docs/validation.md#11-collect-evidence-from-an-azure-deployment). Releases after the first one, with their checks and rollback (`release.sh`), are in the [operations guide, chapter 5](../docs/operations.md#5-releases).

### 5.3 Opt-in follow-up steps

These steps apply only when the corresponding option in the [settings file](#21-settings-file) is on. Their design and known gaps are in [infra/README.md](./README.md#agent-platform-options-opt-in). Each ends by editing the settings file and rerunning `deploy.sh` with the same `DEPLOY_DATE` and mode, which provisions and deploys the existing environment again.

- **AI gateway, private access.** APIM can disable public access only after its private endpoint exists, so after the first deployment with `AI_GATEWAY=apim`, change it to `AI_GATEWAY=apim-private` in the settings file and rerun:

  ```bash
  ./scripts/azd/deploy.sh local --settings .azure/deploy.env
  ```

  Use `remote` instead of `local` for an environment with remote state.

- **Hosted agents** (`AGENT_HOST=foundry-hosted`; one azd environment per bank, from [hosted-agents](./hosted-agents/azure.yaml)). Build the image from the main environment, then deploy the agents from their own azd environment:

  ```bash
  az acr build -r "$(azd env get-value AZURE_CONTAINER_REGISTRY_NAME)" -t "factory-hosted:$(git rev-parse --short HEAD)" --target hosted .
  cd infra/hosted-agents && azd env new hosted-bank-a
  azd deploy
  ```

  The image has the same code without the golden catalogue. Before `azd deploy`, set the values listed in [azure.yaml](./hosted-agents/azure.yaml); it requires the `azd ai agent` extensions. Then return to the repository root, add `HOSTED_AGENT_PRINCIPALS="bank-a:a1:…;bank-a:a2:…;bank-a:a5:…"` to the settings file and rerun `deploy.sh`.

- **Sandboxes** (`DRILL_HOST=aca-sandbox`): build the image with `--build-arg FACTORY_EXTRAS=sandbox`, create a disk image from its digest with the sandbox CLI/SDK, then add `SANDBOX_DISK_IMAGE=<id>` to the settings file and rerun `deploy.sh`.

### 5.4 Continue validation only from another workstation

Without `.azure/<env>/`, read the deployed resources to restore only the azd environment values needed to start evaluation Jobs, collect evidence and run E2E. Terraform state is not restored: do not run `azd provision`/`azd up` in that environment unless it uses [remote state](#43-operating-from-another-workstation).

List the azd environment names deployed in the subscription, then set `ENV_NAME` to the one to continue:

```bash
az group list --query "[?tags.\"azd-env-name\"].{env:tags.\"azd-env-name\", rg:name}" -o table
```

```bash
ENV_NAME="<deployed azd environment name>"; RG="rg-$ENV_NAME"
azd env new "$ENV_NAME" --location japaneast --subscription "$(az account show --query id -o tsv)" --no-prompt
azd env set AZURE_RESOURCE_GROUP "$RG"
azd env set FACTORY_APP_CLIENT_ID "$(az containerapp auth show -g "$RG" -n "ca-$ENV_NAME-bank-a-portal" --query identityProviders.azureActiveDirectory.registration.clientId -o tsv)"
for a in bank-a bank-b fed; do azd env set "$(echo "${a}_PORTAL_URL" | tr a-z- A-Z_)" "https://$(az containerapp show -g "$RG" -n "ca-$ENV_NAME-$a-portal" --query properties.configuration.ingress.fqdn -o tsv)"; done
azd env set LOG_ANALYTICS_WORKSPACE_ID "$(az monitor log-analytics workspace list -g "$RG" --query '[0].customerId' -o tsv)"
# required in a new checkout; without it oracle tests fail as Incomplete
uv run factory kit fetch-schemas
```

## 6. Tear down

In the shell where `DEPLOY_DATE` is exported (in a new shell, export the value printed by the script, or set `ENV_NAME` to a name shown by `azd env list`):

```bash
./scripts/azd/deploy.sh down
```

The script selects the environment and then:

1. Runs `azd down --force --purge`, which runs `terraform destroy` with the same local or remote state as `azd provision` (the `predown` hook runs `sync`).
2. Runs [`leftovers.sh check`](#71-already-exists-during-azd-provision). If anything is left over, it reports it and exits with an error after the remaining steps; review the list and run `./scripts/azd/leftovers.sh purge`.
3. Remote state: deletes this environment's state blob. If the state account is the dedicated one that `deploy.sh` named after this environment (resource group `rg-tfstate-<ENV_NAME>`), it removes the `CanNotDelete` lock and deletes that resource group. A shared state account, which holds other environments' state, is never deleted.
4. Keeps `.azure/<env>/` (environment values and the kit release key). Delete it once nothing else needs the environment: `rm -rf ".azure/<env>"`.

- The azurerm provider purges soft-deleted Key Vaults and AI Services on destroy ([providers.tf](./providers.tf)), so their names can be reused; `leftovers.sh check` reports any soft-deleted object that remains. With `DEFENDER_FOR_AI=on`, `azd down` resets Defender for AI to Free for **the whole subscription**.
- Do not delete only the resource group or `.azure/<env>/`: several resources outlive the resource group, and the next environment with the same name fails with "already exists" ([section 7.1](#71-already-exists-during-azd-provision)).

## 7. Troubleshooting

### 7.1 "already exists" during `azd provision`

Terraform stops with `a resource with the ID "…" already exists - to be managed via Terraform this resource needs to be imported into the State` when Azure has a resource at an address that the environment's state does not track. Resource names are deterministic: `local.token` is derived from the subscription, `AZURE_ENV_NAME` and `AZURE_LOCATION` (see `main.tf`). A new environment with the same three values therefore targets the same IDs as an earlier one; `deploy.sh` names environments by date, so a deployment on another day avoids this; on the same day, `deploy.sh down` checks for leftovers, and a different `ENV_NAME` avoids it. Two causes have been observed:

- **Leftovers from an earlier environment with the same name.** This happens when that environment was removed by deleting its resource group or local state instead of `azd down`. Several resources do not disappear with the resource group. `azurerm_policy_definition.regional_models_only` is subscription scoped. A resource-group budget (`budget-<env>`) was also observed to remain. Diagnostic settings (`diag`) may also stay behind. Microsoft documents that a resource recreated with the same name can inherit the diagnostic settings of the deleted resource ([troubleshooting article](https://learn.microsoft.com/en-us/troubleshoot/azure/partner-solutions/diagnostic-settings)). Compare the diagnostic setting's last `write` with the target's deletion and recreation in the Activity Log: an inherited setting need not have a new `write` after recreation. Missing log entries alone do not establish its origin.
- **A create that Azure finished but Terraform recorded as failed.** For example, `pe-ais-<env>` was created while the Cognitive Services private endpoint connection returned `GatewayTimeout` and `IfMatchPreconditionFailed`. Terraform did not record the endpoint, and the AI account listed no `privateEndpointConnections`.

[leftovers.sh](../scripts/azd/leftovers.sh) finds these objects for the selected environment by comparing Azure with its local or remote Terraform state:

```bash
# read-only; exits 1 when something is left over
./scripts/azd/leftovers.sh check
# deletes what check lists, after asking (--yes skips the question)
./scripts/azd/leftovers.sh purge
./scripts/azd/leftovers.sh delete-untracked "<resource id from the error>"
```

`check` looks for the policy definition, the budget, soft-deleted Key Vaults, AI Services and API Management, the `diag` diagnostic settings and the `app-<env>-factory` Entra application. `purge` never deletes the resource group and deletes the Entra application only if you own it. `delete-untracked` deletes one resource in the environment's resource group after confirming that the state does not track it. For diagnostic settings it accepts both Terraform's `<target ID>|diag` and the ARM `<target ID>/providers/Microsoft.Insights/diagnosticSettings/diag`; both are checked against the state before deleting only the setting, never its target.

To diagnose by hand:

1. Confirm that the address is missing from state. For local state, run `jq -r '.resources[].type' .azure/<env>/infra/terraform.tfstate`; for remote state, run `terraform state list` with the environment's backend. Check the Activity Log to see when and by whom the conflicting ID was written.
2. If the resource is a leftover or half-created, delete it. Examples are `az monitor diagnostic-settings delete --name diag --resource <target ID>`, `az consumption budget delete --budget-name budget-<env> -g rg-<env>`, `az policy definition delete -n <name>` after confirming that no assignment references it, and `az network private-endpoint delete`. Then rerun `azd provision`, and Terraform recreates them from the configuration.
3. Import instead only when the existing resource must be kept and matches the configuration. Use the same state, `TF_DATA_DIR` and `main.tfvars.json` that azd uses for the environment.

For an inherited AI `diag` that matches `ai.tf` (the expected Log Analytics workspace, enabled `audit` logs and `AllMetrics`), prefer import to avoid interrupting logging. With **local state**, select the affected environment, ensure no other Terraform operation is running, then run from the repository root:

```bash
ENV_NAME="$(azd env get-value AZURE_ENV_NAME)"
ENV_INFRA="$(pwd)/.azure/$ENV_NAME/infra"
./scripts/azd/tfstate.sh sync
export TF_DATA_DIR="$ENV_INFRA/.terraform"
export ARM_SUBSCRIPTION_ID="$(azd env get-value AZURE_SUBSCRIPTION_ID)"
terraform -chdir=infra init -input=false
# Keep this secret-bearing backup outside git; do not overwrite an earlier backup.
test ! -e "$ENV_INFRA/terraform.tfstate.before-ai-diag-import" &&
  cp -p "$ENV_INFRA/terraform.tfstate" "$ENV_INFRA/terraform.tfstate.before-ai-diag-import" &&
  chmod 600 "$ENV_INFRA/terraform.tfstate.before-ai-diag-import" &&
  terraform -chdir=infra import -input=false \
    -state="$ENV_INFRA/terraform.tfstate" -var-file="$ENV_INFRA/main.tfvars.json" \
    azurerm_monitor_diagnostic_setting.ai "<target ID>|diag"
terraform -chdir=infra plan -input=false \
  -state="$ENV_INFRA/terraform.tfstate" -var-file="$ENV_INFRA/main.tfvars.json" \
  -target=azurerm_monitor_diagnostic_setting.ai
```

The targeted plan must show no changes for this matching setting; it does not validate the whole deployment. After a successful import, rerun `azd provision --preview` for the full plan, then `azd provision`. Import alone changes state, not Azure resources. With **remote state**, initialize the selected environment's backend as described in [section 4](#4-deploy-with-remote-terraform-state), back up `terraform state pull` securely, and omit `-state` in the import and plan commands above; never import into a local file for a remote environment.

If import reports `Invalid for_each argument` for `ai_users` or `all_identities`, update to the corrected configuration: role-assignment keys come from `var.banks` and the worker-split option, with resource attributes only in values. This preserves the existing role-assignment addresses and makes them known during import; do not work around it by creating or deleting role assignments.

To prevent it, remove environments with `deploy.sh down` ([section 6](#6-tear-down)), whose `azd down` runs `terraform destroy` and removes these resources. If a resource group was deleted directly, delete the leftovers above before reusing the environment name, or deploy a new environment with a different `DEPLOY_DATE` or `ENV_NAME`. Do not edit state by hand.

### 7.2 Other known errors

| Symptom | Fix |
| --- | --- |
| A VNet-integrated Container Apps environment reports unregistered `AllowBringYourOwnPublicIpAddress` | `az feature register --namespace Microsoft.Network --name AllowBringYourOwnPublicIpAddress`, then `az provider register -n Microsoft.Network`, then `azd provision` again |
| `preprovision`: `REQUESTER_UPN, APPROVER_UPN and CAB_MEMBER_UPN must be different people` | Set different UPNs in the [settings file](#21-settings-file), or `DEMO_SINGLE_USER=on` for a demo |
| `preprovision`: `LEGACY_EXPERT_UPN must differ from REQUESTER_UPN` | Set a different expert in the [settings file](#21-settings-file), or `DEMO_SINGLE_USER=on` for a demo |
| A run stays `WaitingForHuman` with reason `CatalogReviewRequired` | Expected after A1: the [legacy expert](#legacy-expert-role) records a catalogue review, then the operator resumes the run with a SimPermit. If nobody can review, set `LEGACY_EXPERT_UPN` and deploy again |
| `preprovision`: `kit-publisher.pem is missing but <env> already pins a kit release public key` | Copy the key from the original workstation ([4.3](#43-operating-from-another-workstation)), or rotate it deliberately with `azd env set KIT_PUBLISHER_PUBLIC_KEY_B64 ""` |
| `deploy.sh: missing sha256sum` or `base64 does not support -w0` on macOS | `brew install coreutils`; the script adds it to `PATH` |
| `deploy.sh: sign in first` or `azd is not signed in` | [Section 1](#1-prerequisites-once-per-workstation-and-tenant) |
| `deploy.sh: Microsoft Graph rejected the cached Azure CLI token`, or Terraform `Finding user with UPN` … `401` `InvalidAuthenticationToken: Continuous access evaluation resulted in challenge` (`TokenCreatedWithOutdatedPolicies`) | The cached token was issued before a role, PIM or policy change. `az logout && az login`, then rerun the same command; the plan failed before changing anything |
| `deploy.sh: <env> uses subscription …` | `az account set --subscription <id>` as printed, then rerun |
| `deploy.sh: <env> uses remote state` / `was provisioned with local state` | Use the mode the environment already has, or [move it](#44-moving-an-existing-environment-to-or-from-remote-state) |
| `deploy.sh: deployed, but a portal is not healthy` | Wait and check again ([5.2](#52-health-check-and-verification)); then inspect the Container App logs |
| `zsh: command not found: #` or stray `#` arguments when pasting manual commands | `setopt interactivecomments` |
| `tfstate: cannot list <account>/<container> using Entra ID` | [Section 4.6](#46-backend-access-checks-and-403-troubleshooting) |
| After deployment, `azd provision --preview` plans to add `liveness_probe` to `azurerm_container_app.fed_monitor` | The environment was deployed by an earlier `deploy.sh` that ran no second provision ([section 3](#3-deploy-with-local-terraform-state), step 4). Run `sh ./scripts/azd/preprovision.sh && azd provision --preview`, confirm that this is the only change, then `azd provision` |
| `azd provision --preview` plans against the wrong state after switching environments | Use `deploy.sh <mode> --preview`, or run `./scripts/azd/tfstate.sh sync` first ([4.7](#47-limitations-of-remote-state)) |
| First deployment: `creating Scheduled Query Rule` … `api-errors` … `Failed to resolve table or column expression named 'ContainerAppConsoleLogs_CL'` | Azure creates this table when the first console log arrives, after the alert. The alert now skips query validation at creation. With an earlier revision, update and rerun the same command; nothing needs to be deleted |
| Browser login shows "Need admin approval" or `AADSTS50105` | [Section 5.1](#51-admin-consent-for-browser-login-once-per-environment) |
