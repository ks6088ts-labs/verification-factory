SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
MAKEFLAGS += --no-builtin-rules

# Single entry point for local checks and CI (.github/workflows/*.yml call these targets).
# Dependencies come from the committed lockfile: `uv sync --frozen` / `uv run --frozen` never re-resolve it, and
# `lock-check` fails when pyproject.toml and uv.lock disagree.
UV_RUN ?= uv run --frozen
PY_PATHS := src tests tools accelerator
EVIDENCE_DIR ?= build/evidence
PUBLIC_OUT ?=
SITE_REVISION ?= local
DEMO_OUT ?= build/demo/local-demo.webm

# Container images used as tools in CI. Pin by digest; refresh with `docker buildx imagetools inspect <image>:<tag>`.
# Override the *_RUN variables to use locally installed binaries, e.g. `make docker-lint HADOLINT_RUN=hadolint`.
HADOLINT_IMAGE ?= hadolint/hadolint:v2.15.1@sha256:32dac94127fd60b7b7e3fbfc65e1383b9b5e25c9bfd7b8536de7a539fe68a12d
TRIVY_IMAGE ?= aquasec/trivy:0.76.1@sha256:790fd66d1697395d8693d1acaa1ea702406a20f109b6fc7bac8db623eca6c06c
GITLEAKS_IMAGE ?= zricethezav/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f
TRIVY_CACHE_VOLUME ?= verification-factory-trivy-cache
# Extra `docker buildx build` flags for local network setups, e.g. proxy build arguments. Empty in CI.
DOCKER_BUILD_FLAGS ?=
HADOLINT_RUN ?= docker run --rm -v "$(CURDIR):/src:ro" -w /src $(HADOLINT_IMAGE) hadolint
GITLEAKS_RUN ?= docker run --rm -v "$(CURDIR):/repo:ro" -w /repo \
	-e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0='*' $(GITLEAKS_IMAGE)
TRIVY_RUN ?= docker run --rm -v "$(CURDIR):/src:ro" -w /src -v $(TRIVY_CACHE_VOLUME):/root/.cache/trivy $(TRIVY_IMAGE)

.PHONY: help
help: ## show this help
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'
.DEFAULT_GOAL := help

# ---
# Setup
# ---

.PHONY: install-deps-dev
install-deps-dev: ## install locked dependencies including dev tools
	uv sync --frozen

.PHONY: install-hooks
install-hooks: ## install Git hooks (prek, reads .pre-commit-config.yaml)
	$(UV_RUN) prek install -f

.PHONY: schemas
schemas: ## fetch pinned ISO 20022 XSDs (SHA-256 verified)
	$(UV_RUN) factory kit fetch-schemas

.PHONY: harness-runtime
harness-runtime: ## pre-download and verify the SDK-pinned Copilot runtime (no model call)
	$(UV_RUN) factory harness prepare-runtime

.PHONY: harness-check
harness-check: ## validate all company profiles and exercise the real SDK with a scripted provider
	$(UV_RUN) factory harness validate --scope bank-a
	$(UV_RUN) factory harness validate --scope bank-b
	$(UV_RUN) factory harness validate --scope federation
	$(UV_RUN) factory harness runtime-check

.PHONY: package-check
package-check: ## build and test the wheel outside the checkout using the locked dependencies
	uv build --all-packages --out-dir build/dist
	$(UV_RUN) python tools/check_harness_package.py

# ---
# Python quality gate
# ---

.PHONY: lock-check
lock-check: ## fail if uv.lock is out of date with pyproject.toml
	uv lock --check

.PHONY: format
format: ## apply ruff fixes and formatting
	$(UV_RUN) ruff check --fix $(PY_PATHS)
	$(UV_RUN) ruff format $(PY_PATHS)

.PHONY: format-check
format-check: ## check formatting
	$(UV_RUN) ruff format --check $(PY_PATHS)

.PHONY: lint
lint: ## lint Python code
	$(UV_RUN) ruff check $(PY_PATHS)

.PHONY: type-check
type-check: ## type-check with pyright
	$(UV_RUN) pyright

.PHONY: docs-check
docs-check: schemas ## documentation pairs, local references, generated evidence indexes and private terms
	$(UV_RUN) python tools/check_docs.py
	$(UV_RUN) python tools/analyze_holdout.py --check
	$(UV_RUN) python tools/evidence_index.py --check
	$(UV_RUN) python tools/check_public.py

.PHONY: site-data
site-data: ## regenerate the numbers and the example of the white paper (site/data.json) from code and evidence
	$(UV_RUN) python tools/build_site.py --data

.PHONY: site-check
site-check: ## white paper: fresh data, same structure in both languages, repository links, no outside resources
	$(UV_RUN) python tools/build_site.py --check

.PHONY: site
site: ## check and build the white paper for GitHub Pages into build/site
	$(UV_RUN) python tools/build_site.py --revision "$(SITE_REVISION)"

.PHONY: public-snapshot
public-snapshot: ## write and check a history-free public snapshot; PUBLIC_OUT defaults to a new temporary directory (never pushes)
	scripts/public_snapshot.sh "$(PUBLIC_OUT)"

.PHONY: kit-check
kit-check: ## regenerate the kit and fail on any diff (no hand-edited expectations)
	$(UV_RUN) python tools/gen_kit.py
	git diff --exit-code -- kit/cases kit/rules golden banks
	@untracked=$$(git ls-files --others --exclude-standard -- kit/cases kit/rules golden banks); \
		if [ -n "$$untracked" ]; then echo "generated files not committed:"; echo "$$untracked"; exit 1; fi

.PHONY: test
test: schemas harness-runtime ## run tests with coverage (synthetic data only, no cloud, no external model calls)
	$(UV_RUN) pytest -q --cov=factory --cov=verigate --cov-report=xml --cov-report=term

.PHONY: eval
eval: schemas accelerator-eval ## deterministic evidence (oracle, kit, drills, recovery, evidence, export, approval, isolation)
	$(UV_RUN) factory eval deterministic --out $(EVIDENCE_DIR)
	$(UV_RUN) factory eval isolation --out $(EVIDENCE_DIR)

.PHONY: accelerator-eval
accelerator-eval: schemas ## verigate evidence: oracle parity, derived suites, mutation adequacy, portability (two domains)
	$(UV_RUN) python tools/accelerator_eval.py --out $(EVIDENCE_DIR)

.PHONY: verigate-demo
verigate-demo: ## run the domain-neutral accelerator end to end on its synthetic orders and Customer API packs (no cloud, no model)
	$(UV_RUN) verigate validate accelerator/packs/orders_edi
	$(UV_RUN) verigate validate accelerator/packs/payments_iso20022
	$(UV_RUN) verigate validate accelerator/packs/api_v2
	$(UV_RUN) verigate demo
	$(UV_RUN) verigate demo --domain api

.PHONY: demo-video
demo-video: ## record the local end-to-end demo as a narrated English WebM (DEMO_OUT; isolated portal, no cloud; downloads a local voice once)
	uv run tools/demo_video.py --out "$(DEMO_OUT)"

.PHONY: accelerator-standalone
accelerator-standalone: ## copy only accelerator/ to an empty directory and run its tests, demos and evidence check there (ADR-I12)
	scripts/accelerator_standalone.sh

.PHONY: ci-test
ci-test: install-deps-dev lock-check format-check lint type-check docs-check site-check kit-check test harness-check package-check eval accelerator-standalone ## run the Python CI gate

# ---
# Workflow, shell and container linting
# ---

.PHONY: workflow-lint
workflow-lint: ## lint GitHub workflows (actionlint) and audit them for security issues (zizmor)
	$(UV_RUN) actionlint
	$(UV_RUN) zizmor --offline --min-severity low .github

.PHONY: shell-lint
shell-lint: ## lint shell scripts with shellcheck
	git ls-files -z -- '*.sh' | xargs -0 $(UV_RUN) shellcheck --severity=warning

.PHONY: docker-lint
docker-lint: ## lint the Dockerfile with hadolint (.hadolint.yaml)
	$(HADOLINT_RUN) Dockerfile

.PHONY: hooks-check
hooks-check: ## run all configured Git hooks against all files
	$(UV_RUN) prek run --all-files --show-diff-on-failure

.PHONY: ci-lint
ci-lint: workflow-lint shell-lint docker-lint ## run CI lint checks for workflows, scripts and the Dockerfile

# ---
# Infrastructure as code (mocked providers, no cloud access)
# ---

.PHONY: tf-init
tf-init: ## terraform init without a backend (retried: the public registry returns transient 5xx errors)
	@for attempt in 1 2 3; do \
		terraform -chdir=infra init -backend=false -input=false && exit 0; \
		echo "terraform init failed (attempt $$attempt of 3)" >&2; \
		if [ "$$attempt" -lt 3 ]; then sleep $$((attempt * 15)); fi; \
	done; exit 1

.PHONY: iac
iac: tf-init ## terraform fmt/validate/test and tflint
	terraform -chdir=infra fmt -check -recursive
	terraform -chdir=infra validate
	terraform -chdir=infra test
	tflint --chdir=infra --recursive

# ---
# Security
# ---

.PHONY: audit
audit: ## audit locked dependencies (all groups and extras) for known vulnerabilities
	@requirements=$$(mktemp); trap 'rm -f "$$requirements"' EXIT; \
		uv export --quiet --frozen --all-groups --all-extras --no-emit-workspace --format requirements-txt --output-file "$$requirements"; \
		$(UV_RUN) pip-audit --requirement "$$requirements" --require-hashes --disable-pip --strict --progress-spinner off

.PHONY: secret-scan
secret-scan: ## scan the full Git history for secrets (gitleaks, .gitleaks.toml)
	$(GITLEAKS_RUN) git . --config .gitleaks.toml --redact --no-banner --verbose

.PHONY: security-scan
security-scan: ## scan files for vulnerabilities, misconfigurations and secrets (Trivy)
	$(TRIVY_RUN) fs \
		--skip-version-check \
		--scanners vuln,misconfig,secret \
		--skip-dirs .venv,.azure,.local,build,infra/.terraform,docs/evidence/runs \
		--exit-code 1 \
		--ignore-unfixed \
		--severity HIGH,CRITICAL \
		.

.PHONY: ci-test-security
ci-test-security: audit secret-scan security-scan ## run CI security scans

# ---
# Container images (both targets; the golden catalogue must only be in the oracle image)
# ---

.PHONY: docker-build
docker-build: ## build app, oracle and hosted images; check the image boundary and scripted SDK startup
	docker buildx build $(DOCKER_BUILD_FLAGS) --build-arg FACTORY_TARGET=app -t factory-app:ci --load .
	docker buildx build $(DOCKER_BUILD_FLAGS) --build-arg FACTORY_TARGET=oracle -t factory-oracle:ci --load .
	docker buildx build $(DOCKER_BUILD_FLAGS) --build-arg FACTORY_TARGET=hosted -t factory-hosted:ci --load .
	@if docker run --rm --entrypoint sh factory-app:ci -c 'test -e /app/golden'; then echo "golden leaked into app image"; exit 1; fi
	docker run --rm --entrypoint sh factory-oracle:ci -c 'test -e /app/golden/bank-a/expectations.json'
	docker run --rm --workdir /tmp factory-app:ci harness runtime-check
	docker run --rm --workdir /tmp factory-hosted:ci harness runtime-check

.PHONY: clean
clean: ## remove local build outputs
	rm -rf build coverage.xml .coverage
