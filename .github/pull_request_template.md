<!-- English and Japanese in one file: GitHub reads a single pull request template. / GitHub は PR テンプレートを 1 ファイルしか読まないため英日併記。 -->

## Summary / 概要

<!-- What changes and why. Link issues, PRD requirement IDs and ADRs. / 変更内容と理由。Issue、PRD 要件 ID、ADR へのリンク。 -->

## Verification / 検証

<!-- Commands run and where (local / CI / Azure). Do not describe a local test as an Azure result. -->
<!-- 実行したコマンドと環境（ローカル / CI / Azure）。ローカル検証を Azure の結果として書かない。 -->

- [ ] `make ci-test` (lint, format, types, docs, kit reproducibility, tests with coverage floor, deterministic evaluation)
- [ ] `make iac` if `infra/` changed / `infra/` を変更した場合
- [ ] `make ci-lint` if workflows, `scripts/` or the `Dockerfile` changed / ワークフロー・`scripts/`・`Dockerfile` を変更した場合

## Checklist / チェックリスト

- [ ] Synthetic data only: no real bank code, customer data, payment messages or production logs. / 合成データのみ。
- [ ] Generated assets (`kit/cases`, `golden/`, `banks/`, evidence indexes, diagrams) were regenerated, not hand-edited. / 生成物は手編集せず再生成した。
- [ ] Acceptance criteria and the oracle were not weakened to fit results; `Unknown` is never counted as a pass. / 受入基準やオラクルを結果に合わせて緩めていない。
- [ ] English `name.md` and Japanese `name.ja.md` were updated together. / 英日の文書を同時に更新した。
- [ ] New or changed design decisions have an ADR. / 設計判断の変更に ADR を追加・更新した。
- [ ] New GitHub Actions are pinned to a commit SHA with a version comment. / 新しい Action はコミット SHA で固定した。
