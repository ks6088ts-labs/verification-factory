# Contribution guide

English | [日本語](./CONTRIBUTING.ja.md)

## How a change is made

1. **State the requirement.** Link the user story or requirement in the [PRD](docs/prd.md). For a new one, write the acceptance criteria and the pass line first.
2. **Record the decision** in an [ADR](docs/adr/README.md) if the change alters the design.
3. **Implement it.** You may use AI, with synthetic or non-confidential material only. You are responsible for the result.
4. **Check it** with the [same commands as CI](#before-opening-a-pull-request). If a check fails, change the code or the design. Never lower the pass line.
5. **Measure it** if you make a claim about behaviour. Keep failed results.

**If you reused the asset elsewhere,** your experience is a contribution too. The [reuse guide](./docs/reuse.md#10-send-back-what-you-learn) lists what to send.

## Development environment

Prerequisites: Python 3.13, [uv](https://docs.astral.sh/uv/), GNU Make, Terraform and [tflint](https://github.com/terraform-linters/tflint). For image, Dockerfile and security scans, also install Docker (the Makefile runs digest-pinned hadolint, gitleaks and Trivy images).

```bash
make install-deps-dev   # uv sync --frozen (locked dependencies and dev tools)
make harness-runtime   # prepare the SDK-pinned runtime; no model call
make install-hooks      # Git hooks from .pre-commit-config.yaml (prek)
# Fetch official ISO 20022 XSDs and verify their pinned SHA-256
make schemas
# http://127.0.0.1:8000
uv run factory dev
```

`make help` lists every target. CI calls the same targets, so a green local run predicts a green CI run.

Agent prompts, Skills and company profiles live under `.github/`. See the [harness guide](docs/agent-harness.md) before changing them. `make harness-check` exercises a scripted provider through the real SDK; `make package-check` verifies the installed wheel outside the checkout. Both are included in `make ci-test`. Do not substitute a mock agent loop or old Azure measurements for these checks.

## Local portal

Open `http://127.0.0.1:8000` and choose a person. The pages show whose turn it is and offer a local button to switch users. Choose `baseline` to run without an AI model. Every run pauses after A1 for an expert review; an operator resumes it with an approved review and a valid SimPermit.

| Local user | Role |
| --- | --- |
| alice | Requester, operator and program office (PMO) |
| bob | Board member (CAB), auditor and resilience lead, who issues SimPermits |
| expert | Reviewer of the legacy specification |
| dave | Second board member |
| carol | Access to Bank-A only |
| agent | Agent identity for checking that human-only operations are refused |

Screenshots of a local `baseline` run (synthetic data, 2026-12-27):

| A failed run and who acts next | One bank blocks the wave |
| --- | --- |
| ![Run page: build gw-b-1.3 failed, with 180 of 200 tests passed; the bank auditor is next](docs/images/ui-run-failed.png) | ![Wave readiness: Bank-A is ready, Bank-B is not ready because mandatory tests failed](docs/images/ui-wave-not-ready.png) |
| **The board decides on a frozen snapshot** | **Monitoring raises an alert** |
| ![Snapshot page: every bank is ready, with 0 of 2 board approvals](docs/images/ui-board-decision.png) | ![Monitoring: Bank-B's rejected payments exceed the limit, with possible responses](docs/images/ui-monitoring-alert.png) |

## Record the local demo video

`make demo-video` records the whole local flow as an English WebM of about five minutes, with spoken narration and short captions: a failed Bank-B run, a Hold, the fixed build, two approvals and a monitoring alert. The default output is `build/demo/local-demo.webm`, with the spoken text beside it as `.vtt`; set `DEMO_OUT` to change it.

[The script](tools/demo_video.py) starts its own portal on a free port with temporary data, so a running `factory dev` and `.local/` are not touched. It uses the baseline mode (no cloud, no product model call) and stops if a result differs from its narration. Bank-A's run and Bank-B's retest are done off camera through the same endpoints. One script plays every role, so the video does not show separation of duties between real people. The narration is synthesized on your machine with [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache-2.0): the first run downloads about 350 MB to the user cache and verifies it by SHA-256. To change the captions or the narration, edit `SCRIPT` in the script. The tools are pinned in the script and are not project dependencies. If Chromium is missing, run `uv run --with playwright==1.64.0 playwright install chromium` once. Do not commit videos.

`--stills docs/images` (`uv run tools/demo_video.py --stills docs/images`) also saves the portal screenshots shown above. Do this after changing a page they show.

## Change the portal pages

The portals are server-rendered Jinja templates in `src/factory/web/templates/` with one stylesheet and one script in `src/factory/web/static/`. There is no build step, CDN or front-end dependency, so the pages work inside a private network.

- **Guidance is not a rule.** [guidance.py](src/factory/web/guidance.py) tells people who acts next, from the same state the services check. The services enforce every rule. When a rule changes, change the guidance and its tests in `tests/test_web.py` too. Give every new reason code a plain-English text; an unknown code is shown as it is.
- **Unknown must stay visible.** Never style `Unknown`, `Incomplete` or a step without a verdict as a success, and never show old data as current when an automatic update fails.
- **Keep pages usable** without JavaScript, with the keyboard only, and in light and dark mode. Do not rely on colour alone.
- **Keep form field names and JSON responses.** `scripts/cloud_e2e.py` and `tools/demo_video.py` use them.

## Azure implementation references in VS Code

Use official MCP servers for current documentation and design guidance. The current [VS Code Copilot configuration](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) uses a workspace-root `.mcp.json` with a top-level `mcpServers` object, not the legacy editor-managed `.vscode/mcp.json` format. This repository commits [.mcp.json](.mcp.json) so contributors share the same workspace registration. It is neither a global setting nor a formal factory runtime capability, and it must not contain credentials.

The file registers these reference servers. Complete the client's normal trust and tool-approval prompts:

| Server | Transport and configuration | Purpose |
| --- | --- | --- |
| `microsoftLearn` | HTTP: `https://learn.microsoft.com/api/mcp`; tools: `microsoft_docs_search`, `microsoft_docs_fetch`, `microsoft_code_sample_search` | Current official documentation and code samples; no API key or sign-in required ([Microsoft Learn MCP](https://github.com/MicrosoftDocs/mcp)) |
| `azureGuidance` | stdio: the command below; environment: `AZURE_MCP_COLLECT_TELEMETRY=false` | Azure/AI best practices, Well-Architected service guides, architecture recommendations, Terraform provider/AVM documentation and Bicep schemas ([Azure MCP](https://github.com/microsoft/mcp/blob/main/servers/Azure.Mcp.Server/README.md)) |

```bash
uvx --from msmcp-azure==3.0.0 azmcp server start --read-only --disable-proxy-tools \
  --tool get_azure_bestpractices_get \
  --tool get_azure_bestpractices_ai_app \
  --tool azureterraformbestpractices_get \
  --tool azureterraform_azurerm_get \
  --tool azureterraform_azapi_get \
  --tool azureterraform_avm_list \
  --tool azureterraform_avm_get \
  --tool azureterraform_avm_versions \
  --tool bicepschema_get \
  --tool cloudarchitect_design \
  --tool wellarchitectedframework_serviceguide_get
```

The official Python package runs in `uvx` isolation and is pinned for reproducible tool contracts. When upgrading, check the official release and verify startup and the exposed tool list again. The explicit server-side allowlist excludes deployment, resource operations, Terraform export and command execution; read-only mode adds a second restriction. External proxy-tool discovery and telemetry collection are disabled for this registration. Existing extension-provided Azure MCP servers are separate and are not restricted by this file.

After registration, use **MCP: List Servers** to start or restart the servers and verify a documentation search in the intended Copilot session. Configuration alone does not prove VS Code discovery. Ask for current official sources before implementation and compare the advice with this repository's constraints; never send confidential code, customer data or production logs. This registration neither deploys Azure resources nor approves migration evidence.

The same file also contains the `factoryHarness` entry, whose canonical registration remains in `.github/mcp.json`. A test keeps both entries identical, so change them together. The factory's guarded SDK runtime does not inherit the reference servers.

## Rules

The [Copilot and contributor instructions](.github/instructions/factory.instructions.md) are authoritative. In brief:

- **Use synthetic data only.** Never put real customer data, payment messages, bank source code or production logs into prompts, issues, tests or fixtures.
- **Do not edit expectations manually.** Regenerate `kit/cases`, `kit/rules`, `golden/` and `banks/` with `tools/gen_kit.py`. CI fails if regeneration produces a diff. [Verification assets](docs/validation.md#12-where-the-verification-assets-come-from) lists which assets are generated, copied, downloaded or written by hand, and how to change each.
- **Oracle rules are data.** Change DemoProfile v1 in `accelerator/packs/payments_iso20022/pack.json` (copied into the kit by `tools/gen_kit.py`). The declarative oracle must keep reproducing the frozen verdicts in `tests/fixtures/oracle_parity.json`; a deliberate rule change needs a new pack version and new evidence, not a refreshed fixture (ADR-I11).
- **The accelerator stands alone.** `accelerator/` (verigate) never imports `factory` or `tools`, hard-codes parent paths or links outside itself, and its documents carry no host-project wording; its tests enforce this (ADR-I12). After changing its core, a pack or an example system, regenerate its evidence with `uv run --frozen verigate evaluate --out accelerator/evidence`. After promoting EV-PARITY, EV-DERIVED, EV-MUTATION or EV-PORTABILITY, refresh its case-study copies with `uv run --frozen python tools/accelerator_eval.py --sync-case-study`. `make accelerator-standalone` (part of `make ci-test`) runs the copied directory outside this repository.
- **Keep the oracle independent.** Do not import `factory.sut` or agent modules from `src/factory/oracle/`.
- **LLMs must not decide pass/fail, approvals or alerts.** Add agent capabilities as typed entries in the probe catalogue (`kit/probes/catalog.json`).
- **Do not create a production path.** Do not add endpoints, tools or credentials capable of switching, rolling back or injecting faults into a real payment system.

## Change the white paper (GitHub Pages)

[site/](site/) holds the white paper that GitHub Pages shows. Its two pages, `page.en.html` and `page.ja.html`, share one stylesheet and the pictures in `site/images/`. The [builder](tools/build_site.py) joins them into one self-contained file for each language.

```bash
make site-data   # recalculate site/data.json after a change to the example gateway or the evidence
make site-check  # fresh data, same structure in both languages, valid links; part of make ci-test
make site        # write build/site/index.html and build/site/ja/index.html
```

To read it in a browser, build it and start a local server from the repository root:

```bash
make site
python3 -m http.server 8765 --bind 127.0.0.1 --directory build/site
```

Open <http://localhost:8765/> for English or <http://localhost:8765/ja/> for Japanese, and stop the server with `Ctrl+C`. After a change, run `make site` again and reload the page; the server can keep running. Opening the HTML files directly also works, except for the link between the languages.

- **Argue, do not report.** Each of the ten chapters answers one question of a reader who has to decide. Put the conditions and limits next to each result, keep unfavourable results, and leave implementation details to the documents.
- **Keep the controls to two.** The contents list links to the chapters, and one checkbox switches from the dark default to light with CSS alone. The builder rejects scripts and buttons.
- Take colours from the variables at the top of `site/style.css`, and check both themes, a narrow window and the print preview.
- Never type a measured number where `site/data.json` has it. Read it with a placeholder such as `{{kpi.mandatory}}`.
- `site/images/cover.jpg` is the picture that other sites show next to a link to the page.
- Link to repository files with `href="repo:docs/prd.md#anchor"`. The builder checks the target and uses the Japanese file on the Japanese page.
- Change both languages together. The check compares their structure, not their meaning, so read both texts.
- Load nothing from other sites. A Content Security Policy in the page blocks it.

[pages.yml](.github/workflows/pages.yml) builds the page for every pull request and keeps it as an artifact. It deploys only from `main` of the public repository. There, set **Settings > Pages > Source** to **GitHub Actions** once.

## Public snapshots

Keep the private repository as the source of truth, including its internal documents and development history. Publish only a snapshot generated by [the public snapshot script](scripts/public_snapshot.sh):

```bash
make public-snapshot
# Or choose an empty output directory outside this checkout:
make public-snapshot PUBLIC_OUT=/absolute/path/to/empty-directory
```

Commit source changes first: the command requires a clean working tree and exports only `HEAD`. When `PUBLIC_OUT` is omitted or empty, it creates a unique temporary directory under `${TMPDIR:-/tmp}` and prints its absolute path on success. Keep `TMPDIR` outside the checkout. The output is retained for review; remove it manually when no longer needed.

The command excludes `docs/internals/`, redacts supported evidence identifiers (including the names of deployed Azure resources), regenerates the evidence index, creates a separate Git repository with one initial commit, and checks the public boundary, documentation and focused tests. File hashes in the run manifests (`EV-RUN*.json`) refer to the original records, not to the redacted copies. It never pushes or changes repository visibility. Review the generated files and commit metadata before publishing. An explicit output directory must be empty and outside the source repository; existing files are not overwritten.

## Before opening a pull request

Run the same checks locally as CI:

```bash
make ci-test           # lockfile, format, lint, types, docs, explainer, kit reproducibility, tests (coverage floor), deterministic evaluation, standalone accelerator
make iac               # terraform fmt/init/validate/test (mocked providers) and tflint
make ci-lint           # actionlint + zizmor, shellcheck, hadolint (Docker)
make hooks-check       # every Git hook on all files
make ci-test-security  # pip-audit, gitleaks over the Git history, Trivy (Docker)
```

`make audit` exports hashed external dependencies from the committed lockfile, including all groups and extras.
It uses `uv export --no-emit-workspace` to omit local workspace packages (the root project and `verigate`),
which have no distribution hashes, while retaining their external dependencies. Hash verification and strict auditing remain enabled.

The targets wrap these commands, which also work without Make:

```bash
uv lock --check
uv run ruff check src tests tools accelerator && uv run ruff format --check src tests tools accelerator
uv run pyright
uv run python tools/gen_kit.py && git diff --exit-code -- kit/cases kit/rules golden banks
uv run pytest -q --cov=factory --cov=verigate   # fails below the coverage floor in pyproject.toml
uv run python tools/check_docs.py
uv run python tools/evidence_index.py --check
uv run python tools/check_public.py
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra init -backend=false && terraform -chdir=infra validate
# mocked providers: opt-in features stay off by default
terraform -chdir=infra test
tflint --chdir=infra --recursive
```

Without Docker, point the scanners at local binaries, for example `make docker-lint HADOLINT_RUN=hadolint` or `make security-scan TRIVY_RUN=trivy`. If image builds need a local network setting, pass build flags without disabling TLS verification, for example `make docker-build DOCKER_BUILD_FLAGS='--build-arg HTTPS_PROXY=http://proxy.example:3128'`. Proxy build arguments are not persisted in the image configuration.

The coverage floor (`fail_under` in `pyproject.toml`) only moves up. Do not lower it, or skip a check, to make a change pass. If a gitleaks finding is a false positive, add a narrow entry (rule, path and match) to `.gitleaks.toml` and explain it in the pull request.

CI checks SQL Server dialect differences (string lengths, `IS 1`, etc.) in the `sqlserver-dialect` job. To check locally, start SQL Server, set `DATABASE_URL_TEMPLATE` and run `tests/test_platform.py` and `tests/test_web.py` (see [ci.yml](.github/workflows/ci.yml) for the value format).
Use only disposable test databases: create `bank_a`, `bank_b` and `federation` first. When a template is configured, the `env` fixture drops application tables in all three databases before each test; a temporary `DATA_DIR` alone does not isolate these databases.

### GitHub workflows

The [Makefile](Makefile) runs the same checks locally and in CI (`make help`). GitHub settings, templates and Copilot rules are in [.github/](.github/). Actions are pinned to commit SHAs and do not persist checkout credentials.

| Workflow | What it checks or does |
| --- | --- |
| [ci](.github/workflows/ci.yml) | Lockfile, lint, types, documents, kit regeneration, tests (80% coverage floor), deterministic evidence, SQL Server 2022, Terraform and tflint, Trivy, and image separation. `ci-gate` summarizes the results; SQL Server tests do not test Azure SQL itself |
| [lint](.github/workflows/lint.yml) | actionlint, zizmor, shellcheck, hadolint |
| [security](.github/workflows/security.yml), [codeql](.github/workflows/codeql.yml) | pip-audit, gitleaks, Trivy file-system scan; CodeQL `security-extended` |
| [kit-release](.github/workflows/kit-release.yml), [deploy](.github/workflows/deploy.yml) | Test kit with build provenance; `azd deploy` through OIDC with image attestations |
| [eval](.github/workflows/eval.yml), [scorecard](.github/workflows/scorecard.yml) | Evaluation in a VNet Job when `EVAL_JOB` is set; OpenSSF Scorecard when the repository is public |

Require `ci-gate`, `lint`, `security` and `codeql` in a ruleset for `main`. Rulesets need a public repository or a paid plan. Uploading code-scanning results needs a public repository or GitHub Advanced Security, and attestations need a public repository or GitHub Enterprise Cloud. In a private repository, results stay as SARIF artifacts unless `GHAS_ENABLED` and `ATTESTATIONS_ENABLED` are `true`.

## Commits and pull requests

- Keep each pull request focused on one purpose. Add or update an ADR (`docs/adr/`) when changing a design decision.
- When changing evidence values (`docs/evidence/`), explain how they were collected and their execution environment (local/Azure).
- Pin every GitHub Action to a full commit SHA with the version in a comment, and set `persist-credentials: false` on checkout. `make workflow-lint` fails otherwise.
- Use the [pull request template](.github/pull_request_template.md) checklist. Issues use the [issue forms](.github/ISSUE_TEMPLATE/).

## Documentation

Use English `name.md` as the canonical document and Japanese `name.ja.md` as its complete translation, beside it. Preserve ADR IDs and use English ASCII stems (ADRs: `ADR-<ID>_<kebab-slug>`); update both languages and their links together. Logs, tool-recognition files and the Markdown evaluation inputs under `synthetic/legacy-gateway/` are explicit exceptions.

See [AGENTS.md](AGENTS.md) and [documentation instructions](.github/instructions/documentation.instructions.md). Regenerate evidence indexes with `uv run python tools/evidence_index.py`; never hand-copy measurements. Run the three documentation checks above (`make docs-check`). Automated checks do not replace a full translation review.

## Security

Do not disclose vulnerabilities in public issues. Report them using [SECURITY.md](SECURITY.md).
