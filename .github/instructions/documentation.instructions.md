---
description: "Use when creating, translating, renaming or linking Markdown documentation. Covers English canonical files, Japanese translations, exceptions, generated indexes and documentation validation."
applyTo: "**/*.md"
---

# Bilingual documentation

- Ordinary documentation is an English `name.md` and Japanese `name.ja.md` pair in the same directory. This includes README, CONTRIBUTING, SECURITY, requirements, guides, research, ADRs, internal documents and attribution notices.
- Public guides sit directly in `docs/`, one per question a reader has (design, threat model, validation, operations, reuse, agent harness). Extend the guide that covers a topic before you add a file, and do not restate it elsewhere. The only directories in `docs/` are `adr/`, `research/`, `evidence/`, `images/` and the private `internals/` ([the checker](../../tools/check_docs.py) rejects others; see the [docs index](../../docs/README.md#layout-and-authority)). `docs/internals/` holds private material excluded from public releases, with one further level of subdirectories. Do not add deeper directories; `evidence/` and `images/` paths are fixed by code and generators.
- Public/private boundary: files outside `docs/internals/` must not link into it ([the link checker](../../tools/check_docs.py)) or carry the terms listed in its private term list ([the public checker](../../tools/check_public.py)). Internal documents may link to public ones. Decide where a new document belongs before writing it; project-, event- or organisation-specific material goes in `docs/internals/`. Public releases are made only with `make public-snapshot`, which drops `docs/internals/`.
- Preserve ADR IDs. File stems are English ASCII and shared by both languages; ADRs use `ADR-<ID>_<kebab-slug>` (enforced by [the checker](../../tools/check_docs.py)). Do not introduce `.en.md`. When renaming, update every reference in the same change.
- Record demo rehearsals, video takes and portal captures in the private history under `docs/internals/`.
- `accelerator/` is a self-contained publication (ADR-I12). Its Markdown (README, `docs/`, `evidence/`) follows the same bilingual pair rules, but links only inside `accelerator/` and never mentions the host project; host-specific mappings stay outside it. `accelerator/docs/` is not part of the top-level `docs/` layout.
- Update both files together. Preserve section structure, requirements/ADR/source IDs, tables, footnotes, calculations, units, dates, code and qualifications. Translate prose completely; do not replace it with a summary.
- Use same-language local links, adjusting translated heading fragments as well as filenames. Add reciprocal language navigation, but do not modify supplied source bodies kept under `docs/internals/given/`; use indexes to find their translations.
- Distinguish given conditions, external facts, proposals, measurements and unknowns. Keep old Azure observations separate from corrected local tests; never imply that translation establishes implementation, compliance, approval or new measurements.
- Requirements are in the [PRD](../../docs/prd.md); follow the [ADR recording rules](../../docs/adr/ADR-000_decision-record-operating-rules.md) and [research citation rules](../../docs/research/README.md).

## Explainer (GitHub Pages)

- `site/page.en.html` and `site/page.ja.html` explain the project to software engineers. They follow the same bilingual rules: change both together, and translate completely.
- They explain the documents and never add a requirement, decision or measurement. Numbers come from `site/data.json`, which `make site-data` generates from code and evidence. Do not edit that file by hand.
- When you change a fact, term or anchor that the pages use, update them in the same change and run `make site-check`. See [CONTRIBUTING](../../CONTRIBUTING.md#change-the-explainer-github-pages).

## Explicit exceptions

The shared classification is maintained in [the checker](../../tools/check_docs.py):

- `synthetic/legacy-gateway/`: all Markdown, including README, is evaluation input. Preserve bytes and paths; do not add translated siblings or navigation.
- Tool-recognized files: `AGENTS.md`, `SKILL.md`, `copilot-instructions.md`, `*.instructions.md`, `*.agent.md`, `*.prompt.md` and `.github/pull_request_template.md` (GitHub reads only one template, so it is a single bilingual file). Keep their discovery names and metadata; do not create translation counterparts.

These are not blanket exemptions for other documents in the same directory. JSON/XML evidence, schemas, fixtures and images are not translation targets.

## Generated documentation and checks

- [The evidence generator](../../tools/evidence_index.py) writes both evidence README languages from the same records. Change its rendering, then run `uv run python tools/evidence_index.py`. Do not change raw evidence to make its documentation pass.
- Run `uv run python tools/check_docs.py` and `uv run python tools/evidence_index.py --check`. Broken pairs, local targets, heading fragments or stale generated output must fail explicitly.
- External URL availability and semantic translation fidelity are not proved by these checks. Review the translation against its full source.
