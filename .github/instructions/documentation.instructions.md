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
- Update both files together. Preserve section structure, requirements/ADR/source IDs, tables, footnotes, calculations, units, dates, code and qualifications. Carry over every fact and qualification; do not replace prose with a summary. The Japanese sentences follow the [Japanese prose](#japanese-prose) rules, not the English sentence structure.
- Use same-language local links, adjusting translated heading fragments as well as filenames. Add reciprocal language navigation, but do not modify supplied source bodies kept under `docs/internals/given/`; use indexes to find their translations.
- Distinguish given conditions, external facts, proposals, measurements and unknowns. Keep old Azure observations separate from corrected local tests; never imply that translation establishes implementation, compliance, approval or new measurements.
- Requirements are in the [PRD](../../docs/prd.md); follow the [ADR recording rules](../../docs/adr/ADR-000_decision-record-operating-rules.md) and [research citation rules](../../docs/research/README.md).

## Japanese prose

These rules apply to `*.ja.md`, `site/page.ja.html` and the Japanese strings in the generators, except private documents under `docs/internals/`.

- Write each paragraph as a Japanese engineer would write it for a colleague. Take the point of the English paragraph, then build the Japanese from that point; do not convert it sentence by sentence. Splitting, joining and reordering sentences inside a section is fine.
- Use です・ます in body text. Headings, table cells and short list items may be noun phrases or plain form; keep one form within a table or list.
- Connect reasons, conditions and contrasts (ため、ので、ただし、一方). Do not line up short declarative sentences or slogans such as 「AIが探し、規則が判定し、人が決める。」.
- Do not open a paragraph with a one-word bold label (「**境界。**」「**何か。**」). Work it into the sentence, or use a subheading or a `用語：説明` list when there are really several parallel items. Labels that a tool reads, such as `- **脅威：**` in the threat model, stay.
- Open a document with one sentence that says who it is for and what they will learn, not 「このガイドは、〜のためのものである」.
- Avoid literal renderings: 「誰も〜していない」→「未測定です」「〜した例はありません」; 「〜を持たない」→「〜はありません」; 「〜が要る」→「〜が必要です」; 「〜を意味する」「〜を示す」 only when something really means or shows it. Drop pronouns (それ、これ、その) and 「〜すること」 that Japanese does not need.
- Use ordinary technical words. No childish paraphrase (見張り役、わな、指紋) and no invented compound.
- Never change the strength of a claim: limits, unknowns, conditions, `[提案]`/`[実測]` labels, numbers, dates, IDs, code and citations keep their meaning.

| English | Japanese |
| --- | --- |
| oracle | オラクル（first use: 合否を判定する独立したサービス） |
| cutover / switch | 切り替え; 切替 inside compounds (切替日、模擬切替) |
| test of a participant or a migration / software test | 試験 / テスト |
| drill | 訓練 |
| defect, planted fault / mutant | 欠陥、意図的に仕込んだ欠陥 / 変異 |
| pass line, threshold agreed in advance | 合格基準 |
| alert | アラート |
| fallback / rollback / fix forward | フォールバック（代替運用） / 切り戻し / 前方修正（切り戻さずに修正して進める） |
| Ready / NotReady / Unknown | 準備完了 / 準備未完了 / 不明; code values stay in English |
| receipt | レシート（first use: 署名付きの要約） |
| domain, pack | ドメイン、パック |
| white paper | ホワイトペーパー |
| evidence / grounds | 証拠 / 根拠 |
| each bank, inside the bank | 各銀行、銀行内（not 各行、行内, which read as "row"） |
| who, mechanism | 誰、仕組み |

Example. Literal: 「このガイドは、ファクトリーを運用する人のためのものである。何を監視するか、誰が動くか、壊れたら何をするかを示す。」 Natural: 「ファクトリーの運用担当者に向けて、監視項目、対応の分担、障害時の手順をまとめています。」

Example. Literal: 「**何か。** verigateは、移行の試験結果を、人がレビューできる規則で判定するPythonのツールキットである。クラウドもAIも要らない。」 Natural: 「verigateは、移行試験の結果を判定するPythonツールキットです。判定に使う規則は人がレビューできる形で書き、クラウドやAIがなくても動きます。」

## White paper (GitHub Pages)

- `site/page.en.html` and `site/page.ja.html` are a white paper with ten chapters and references: summary, problem, gap, pattern, architecture, evidence, trade-offs, fit, lessons, conclusion. Argue for the reader's decision instead of reporting what was done, put conditions and limits next to each result, and prefer figures and tables.
- The contents list links to the chapters, and one checkbox switches the dark default to light with CSS alone. Scripts, tabs and buttons are not allowed. Use the colour variables in `site/style.css`, so that both themes and print work.
- The two pages follow the same bilingual rules: change both together, and translate completely.
- They explain the documents and never add a requirement, decision or measurement. Numbers come from `site/data.json`, which `make site-data` generates from code and evidence. Do not edit that file by hand.
- When you change a fact, term or anchor that the pages use, update them in the same change and run `make site-check`. See [CONTRIBUTING](../../CONTRIBUTING.md#change-the-white-paper-github-pages).

## Explicit exceptions

The shared classification is maintained in [the checker](../../tools/check_docs.py):

- `synthetic/legacy-gateway/`: all Markdown, including README, is evaluation input. Preserve bytes and paths; do not add translated siblings or navigation.
- Tool-recognized files: `AGENTS.md`, `SKILL.md`, `copilot-instructions.md`, `*.instructions.md`, `*.agent.md`, `*.prompt.md` and `.github/pull_request_template.md` (GitHub reads only one template, so it is a single bilingual file). Keep their discovery names and metadata; do not create translation counterparts.

These are not blanket exemptions for other documents in the same directory. JSON/XML evidence, schemas, fixtures and images are not translation targets.

## Generated documentation and checks

- [The evidence generator](../../tools/evidence_index.py) writes both evidence README languages from the same records. Change its rendering, then run `uv run python tools/evidence_index.py`. Do not change raw evidence to make its documentation pass.
- Run `uv run python tools/check_docs.py` and `uv run python tools/evidence_index.py --check`. Broken pairs, local targets, heading fragments or stale generated output must fail explicitly.
- External URL availability and semantic translation fidelity are not proved by these checks. Review the translation against its full source.
