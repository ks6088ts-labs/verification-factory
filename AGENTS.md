# Repository guidelines

## Documentation

- English `name.md` is canonical; its Japanese translation is `name.ja.md` beside it. Preserve ADR IDs; file stems are English ASCII (ADRs: `ADR-<ID>_<kebab-slug>`). Update both languages in the same change.
- Link to the reader's language where a translation exists. Keep requirements, tables, citations, measured values and limitations aligned; a summary is not a translation.
- Tool-discovery instruction files, the single bilingual `.github/pull_request_template.md` and Markdown under `synthetic/legacy-gateway/` are explicit exceptions. The latter is evaluation input, including its README: do not translate it or add navigation.
- `site/` is the bilingual white paper for GitHub Pages. It explains the documents and never overrides them. It has ten chapters and references, argues from the problem to the pattern, evidence, trade-offs and fit, and is dark by default. A contents list and a CSS-only theme switch are its only controls: no tabs, buttons or scripts. Its numbers come from the generated `site/data.json` (`make site-data`); `make site-check` compares both languages and all links.
- Follow [documentation instructions](.github/instructions/documentation.instructions.md). Regenerate evidence indexes rather than editing their output.

## Architecture and safety

- Use fabricated data only. Never introduce real bank code, customer data, payment messages, production logs, or a production payment execution path.
- The oracle decides test results independently; LLMs never decide pass/fail, approvals or alerts. Missing or stale evidence stays `Unknown`/`Incomplete`.
- Never hand-edit generated expectations, weaken acceptance criteria to fit results, or describe a proposal/local test as an Azure deployment or customer approval.
- Preserve the app/oracle image boundary and typed tool catalogue. Detailed constraints are in [factory instructions](.github/instructions/factory.instructions.md).
- `accelerator/` (verigate) is self-contained (ADR-I12): the factory depends on it, never the reverse; nothing in it imports `factory`, links outside it or mentions the host project. `make accelerator-standalone` proves it runs alone.
- Product requirements live in [the PRD](docs/prd.md), design rationale in [ADRs](docs/adr/README.md) with their [research](docs/research/README.md), and observations in [the evidence index](docs/evidence/README.md). These have different authority.
- `docs/internals/` holds private material that is excluded from public releases. Keep project- or organisation-specific content there; nothing outside it may link into it or carry its terms (`tools/check_docs.py` and `tools/check_public.py`, run by `make docs-check`). Publish only through `make public-snapshot`.

## Development

- Use `uv` and the committed lockfile; CI restores dependencies with `uv sync --frozen`. Keep default tests synthetic, with no cloud or model calls.
- The [Makefile](Makefile) is the single entry point for local checks and CI (`make help`). Run `make ci-test` before a pull request, plus `make iac` for Terraform and `make ci-lint` for workflows, scripts and the Dockerfile; see [CONTRIBUTING.md](CONTRIBUTING.md) and [CI](.github/workflows/ci.yml).
- Pin every GitHub Action to a full commit SHA with a version comment and `persist-credentials: false`; `make workflow-lint` (actionlint, zizmor) enforces this.
- For documentation changes run `uv run python tools/check_docs.py` and `uv run python tools/evidence_index.py --check`; for changes to those tools also run their focused tests.
- Preserve source citations and ADR status/reassessment rules. If Terraform diagrams change, update their generator, not only generated SVGs.
