# Company-configurable Copilot SDK harness

English | [日本語](./agent-harness.ja.md)

This guide is for people who configure the AI agents for their company, and for people who start or inspect runs from VS Code or Copilot CLI. You can change prompts, models, tools and limits by editing files, without changing Python. Configuration cannot give an agent more authority.

The harness is the shared code that runs the agents. Python callers, workers, hosted agents and the IDE entry all use the same configuration resolver and the same guarded runner ([ADR-I10](./adr/ADR-I10_shared-copilot-sdk-harness.md)).

| If you want to | Read |
| --- | --- |
| Find the file that controls a setting | [Section 1](#1-configuration-authority) |
| Change a company's model, limits, tools or prompts | [Section 2](#2-change-a-company-without-changing-python) |
| Start or inspect a run from an IDE | [Section 3](#3-use-it-from-vs-code-or-copilot-cli) |
| Prepare the runtime, or build containers and hosted agents | [Section 4](#4-python-containers-and-hosted-execution) |
| Understand what is enforced and what is recorded | [Section 5](#5-enforcement-and-reproducibility) |
| Upgrade from an earlier version | [Section 6](#6-breaking-changes-and-validation) |

**Status (2026-12-23).** Agents run on **Microsoft Copilot SDK 2.0.1 with runtime 1.0.114**. Workers used it in Azure with live models on 2026-12-12 ([results](./evidence/README.md#current-version-azure-revalidation-2026-12-12)). The IDE entry and the hosted agents have been tested only locally. All data is fabricated and nothing here has been approved. The [documentation index](./README.md#terminology-and-limitations) holds the shared status and limitations.

## 1. Configuration authority

To change a setting, edit the file that owns it.

| File | What it controls |
| --- | --- |
| [bank-a.json](../.github/harness/profiles/bank-a.json), [bank-b.json](../.github/harness/profiles/bank-b.json) | One company's settings for bank runs |
| [federation.json](../.github/harness/profiles/federation.json) | Federation settings, including the A4 explanations |
| [default.json](../.github/harness/profiles/default.json) | Default model, run limits, timeouts, retries and settings for each role |
| [agents/](../.github/agents/) | Role instructions in native `.agent.md` files, and the `factory-run` entry for IDEs |
| [skills/](../.github/skills/) | Shared `SKILL.md` instructions, with optional read-only resources |
| [harness.json](../.github/harness/harness.json) | Schema and runtime versions, the five registered roles, the default profile, and which profile each scope uses |
| [mcp.json](../.github/mcp.json) | The canonical registration of the `factoryHarness` MCP server for Copilot CLI. The server is bound to one scope. The root [.mcp.json](../.mcp.json) holds the same entry for VS Code |

**How settings are combined.** The harness reads the default profile first, then one company profile. Objects are merged and lists are replaced. A changed model must be on the deployment's allow-list, and it is stored in the run's snapshot.

**What is rejected.** The following are errors: unknown fields, `null` overrides, unregistered tools or roles, duplicate keys, missing files and paths outside the configuration root.

**What configuration cannot do.** It cannot add roles, tool code, oracle rules, approvals or production capabilities. Bank runs use A1, A2, A3 and A5. A4 runs in the federation monitor.

### Compare runs correctly

Record the mode and the resolved profile of each run, not only the model name.

- A `baseline` run uses no model. It can still show that a request is refused.
- In a `hybrid` trace, separate the fixed sweep from the probes that the model selected afterwards. Only the later probes show a choice made by a model.
- Neither a trace nor an IDE conversation replaces a [reviewed package and a wave decision](./design.md).

## 2. Change a company without changing Python

1. Edit the company's profile, for example `bank-b.json`.
2. If you changed the tools, update the role instructions to match. The harness does not do this for you.
3. Validate the result and inspect the resolved settings:

```bash
make install-deps-dev harness-runtime schemas
uv run --frozen factory harness validate --scope bank-b
uv run --frozen factory harness inspect --scope bank-b
make harness-check
```

`validate` and `inspect` call no model. `harness-check` runs the real SDK and runtime against a **scripted provider**. Your edits affect new runs only.

This example selects an approved model, reduces the budget and the number of optional drills, and restricts the tools of A1:

```json
{
  "profile_id": "bank-b",
  "model": "gpt-4o",
  "limits": {"max_llm_calls": 20, "max_tokens": 60000},
  "agents": {
    "a1-understanding": {
      "tools": ["get_static_graph", "read_asset", "submit_catalog"],
      "skills": ["factory-gateway-understanding"]
    },
    "a3-resilience-drill": {"max_optional_drills": 2}
  }
}
```

### Profile fields

| Level | Fields |
| --- | --- |
| Profile | `profile_id`, `model`, `limits`, `reasoning_effort`, `llm_timeout_s`, `llm_max_retries`, `deadline_s`, `max_optional_drills`, `agents` |
| Additional fields for one role | `definition`, `tools`, `skills` |

`definition` names a replacement `.agent.md` file. Its path is relative to `.github/`, and the role name must stay the same.

`reasoning_effort` is `low`, `medium` (default), `high` or `xhigh`. It is sent only to models that [the registry](../src/factory/governance.py) lists as reasoning models. The setting `FACTORY_DEFAULT_MODEL`, which Terraform sets in `in-country` mode, replaces the model of every profile.

### Prompts and knowledge

Change wording in `.agent.md` or `SKILL.md`. Add knowledge as a named skill. Read-only `.md`, `.txt` and `.json` files in a skill's `references/` or `assets/` directory are given to the agent as context of limited size.

A skill cannot read the file system, run scripts, import executable code or load remote code. One file may hold at most 128,000 bytes, and one bundle at most 1,000,000 bytes.

## 3. Use it from VS Code or Copilot CLI

### Start a run on the local portal

1. Prepare the dependencies and runtime as in section 2, then start the synthetic portal: `uv run --frozen factory dev`.
2. Set the environment of the MCP host:

   ```bash
   export BANK_ID=bank-a
   export FACTORY_API_URL=http://127.0.0.1:8000/bank-a
   export FACTORY_MCP_DEV_USER=alice
   ```

3. Open the repository in your client, and accept the workspace trust and MCP prompts. Copilot CLI reads `.github/mcp.json`. VS Code reads [.mcp.json](../.mcp.json), which also lists the [Azure reference servers](../CONTRIBUTING.md#azure-implementation-references-in-vs-code). These files grant no permission by themselves.
4. Select the **factory-run** agent. Ask it to validate the harness, to start a run that you explicitly request, or to inspect a run or evidence ID that you know.

### Continue after A1

Every bank run, including `baseline`, stops after A1 in `WaitingForHuman/CatalogReviewRequired`. A person with the role `Bank.<bank>.LegacyExpert` (the local user `expert`) must record `Approved` or `Returned`. You cannot do this through MCP, and the tests use separate human services for it.

To resume, the run needs an approved review and a valid SimPermit, the drill permit issued by a person. The worker then checks the kit's signature and digest, the source, the profile and the review again. It rejects a changed `KIT.json` before A2. If the source or the profile has changed, start a new run. Corrections by the expert never alter the oracle's expectations.

### Connect to another bank, portal or workspace

| Target | What to change |
| --- | --- |
| Bank-B | Change `BANK_ID` and the URL |
| A remote portal on Azure | Clear `FACTORY_MCP_DEV_USER`. Set `FACTORY_API_URL` to an HTTPS address, and set `FACTORY_API_SCOPE`, for example `api://<application-client-id>/.default` |
| Another workspace | Run `uv run --frozen factory harness export-mcp --out <workspace>/.mcp.json`. It never overwrites a file, so merge an existing one by hand |

For a remote portal, the Azure Identity credentials need the API roles. No tokens are stored, and development sign-in is rejected. The registration accepts defaults in the form `${NAME:-default}`.

### What the MCP tools can and cannot do

There are four tools: `validate_harness`, `start_run`, `get_run` and `get_evidence`. They cannot issue permits, review, resume, accept or resubmit evidence, close, sign, approve or run commands.

The API checks roles. The MCP bridge checks the bank and sends the digest of the configuration bundle that it expects. It rejects a server with a different configuration, and it reuses idempotency keys.

**Formal execution happens only in the shared SDK runner.** IDE chats are drafts. They are never verdicts, evidence signatures or human acceptance.

### What has not been verified

It is **unverified** whether Copilot CLI accepts `type: stdio` or `type: local` in the registration, because the check was skipped in an untrusted checkout. Do not grant trust just to test this, and do not rewrite the registration on a guess. A test keeps the two `factoryHarness` entries identical. The checks of the export and the bridge do not prove that a client discovers the server.

## 4. Python, containers and hosted execution

### Common tasks

- **Prepare the runtime.** Run `make harness-runtime`. It downloads the runtime in advance and verifies its checksum. Nothing is downloaded at startup. To use a binary that you have already provisioned, set `FACTORY_COPILOT_CLI`. It must have the same version.
- **Use another reviewed configuration.** Set `FACTORY_HARNESS_DIR` to its root. A missing directory is an error. Otherwise a checkout loads `.github/`, and an installed wheel loads the same assets from its package. The current directory and personal Copilot settings never apply.
- **Call it from Python.** Use the run service or the orchestrator. The shared code is in [harness/](../src/factory/harness/). Typed tools and verification stay in the domain modules.
- **Choose where agents run.** Set `AGENT_HOST`.

| `AGENT_HOST` | Where the agents run |
| --- | --- |
| `inprocess` | The worker owns the execution, and the runtime is a managed child process |
| `foundry-hosted` (opt-in) | A1, A2 and A5 run as hosted agents. A3 stays with the worker, which checks permits. A4 stays in the federation monitor |

### What the images contain

The app image and the hosted image contain the configuration and the runtime. They never contain the golden catalogue, which holds the expected answers. The wheel contains no signed kit, synthetic assets or oracle data.

### Isolation and model access

The harness explicitly selects `RuntimeConnection.for_spawned_stdio`, although SDK v2 runs in-process by default. A crash is therefore isolated, and each run gets a private HOME, environment and working directory. `COPILOT_SDK_DEFAULT_CONNECTION` cannot override this choice.

Inference uses the existing Azure endpoint, approved deployments and managed identity. The transport calls the Azure OpenAI Responses API with `store=false`, because GPT-6 models accept tools together with reasoning only there. The service keeps no conversation: encrypted reasoning items are held in memory for one agent run and sent back with the calls they led to. It never uses a developer's Copilot subscription. The harness adds no Azure service or deployment.

## 5. Enforcement and reproducibility

### Limits for one run

| Scope | Default limit |
| --- | --- |
| One bank run | 5 plans, 30 model calls, 200,000 tokens |
| A4 | 2 calls, 8,000 tokens, 20 s |

A limit for one role never restores budget that has been spent. One response can exceed the token limit. In that case its tools and all later calls are blocked. If the usage is unknown, the whole remaining allowance is reserved, and a lost reply from a hosted agent keeps its reservation. A reservation is not the billed usage.

### What an agent can reach

The SDK runs in empty mode with an explicit list of tools and skills. There are no MCP servers from the environment, no inherited GitHub sign-in, and no shell or network tools. Only typed tools bound in code skip the permission prompt. They must still pass the charter, profile, scope, budget and policy checks. Every other request is denied.

The host owns one named inference connection and an explicit model definition, and the configured deployment is the model named in the request. CAPI is disabled, so the bring-your-own-key (BYOK) setting cannot enable inference through a developer's subscription.

### How each model call is checked

`CopilotRequestHandler` controls every model call synchronously, in this order: check the policy, durably reserve the call, send a bounded Azure request, verify the usage, apply the output policy, and release the result. Asynchronous usage events and the soft caps of AI Credits do not decide the budget.

### What a run records

Each run stores its resolved configuration and the full SHA-256 in the bank's private SQL. The snapshot covers prompts, skills, policy, model, limits, runtime IDs and a fingerprint of the tool contracts. A resumed run uses this snapshot. `prompt_version` is for display only. APIs, traces, registry exports and manifests carry this provenance without the text of the prompts.

### How results are verified again

- **Hosted agents (contract v2).** The run, bank, role, bundle, policy, tools, usage and output shape are checked. The worker still verifies the A1 citations, replays A2 on its own oracle, and checks the references and numbers in A5.
- **A5 prose.** It is never verified automatically. It stays `Unverified`, or is marked `Contradicted` when it claims a pass that the results deny. People review the content.
- **Evidence package.** A separate check requires the full set of artifacts, unique IDs, the right versions and scope, and the registered bytes.
- **Failure.** An explicit AI failure or an exhausted budget makes the result Incomplete.

## 6. Breaking changes and validation

### Upgrade an existing installation

1. Run `make install-deps-dev harness-runtime`. It removes the old distribution, installs `microsoft-copilot-sdk==2.0.1` and prepares runtime 1.0.114. `import copilot` is unchanged. Never install both distributions together, because they share the `copilot` namespace.
2. Move the old settings `AOAI_DEPLOYMENT`, `BUDGET_MAX_PLANS`, `BUDGET_MAX_LLM_CALLS`, `BUDGET_MAX_TOKENS`, `LLM_TIMEOUT_S` and `LLM_MAX_RETRIES` into profiles. If one of them is not empty, validation fails. `AOAI_ENDPOINT` and `AOAI_DEPLOYMENTS` remain deployment inputs. `AOAI_API_VERSION` is no longer used.
3. Update the worker image and the hosted image together. They must match in `factory.hosted/v2` and in the pinned SDK and runtime versions. Mismatched bundles do not run.
4. Start new runs. Snapshots from the old SDK, and old runs without a trustworthy snapshot, cannot resume. Never rewrite signed evidence, and never attribute today's configuration to an old run.

If you have no model endpoint, choose `baseline`, as the local portal does. Schema initialization adds nullable columns for the snapshot and its digest.

There is no v1 adapter and no fallback to another transport. Agent Framework has been removed. Offline tests run the real SDK loop with a scripted provider.

### Validate a change

Run `make ci-test`, `make ci-lint` and `make docker-build`. For Terraform changes, also run `make iac`.

The Python gate also installs the built wheel outside the checkout. Focused tests cover changes to company settings only, real SDK tool calls, budgets and cancellation, policy, snapshots, MCP authorisation, and the repeated verification of hosted results.

Old results for quality, latency and cost do not apply to this version. Live Azure calls, other operating systems, reconciliation with billing, and the US-21 gates for model selection need their own evidence.

## Sources

- [SDK 2.0.1 release](https://github.com/microsoft/copilot-sdk/releases/tag/v2.0.1), [Python distribution](https://pypi.org/project/microsoft-copilot-sdk/2.0.1/)
- [SDK v2 migration guide](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/v2-breaking-changes.md), [in-process hosting tradeoffs](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/setup/in-process-runtime.md)
- [Copilot custom agents and SDK loading](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/custom-agents)
- [Shared customization locations](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/customization-locations)
- [SDK empty mode and isolation](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/multi-tenancy)
- [Skills](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/skills), [usage](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/usage-and-billing), [session limits](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/session-limits)
- [Runtime preparation](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/bundled-cli), [Azure BYOK](https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/byok)
- [VS Code agent compatibility](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference), [MCP configuration](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
