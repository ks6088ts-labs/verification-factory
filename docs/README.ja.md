# ドキュメント索引

[English](./README.md) | 日本語

目的に合う文書を探すためのページである。証拠の区分、共通の限界、文書間の優先順位も、ここで定める。システムの内容と動かし方は、[参照実装](../README.ja.md)から読み始める。

提案の要点は次のとおりである。多数の参加者が一緒に移行するときは、切替の準備が整ったことを、参加者がそれぞれ証拠で示す。その証拠を作る作業はAIエージェントに手伝わせてよいが、本番の操作は決してさせない。試験の合否は独立した判定器が決め、各段階は人が承認し、詳しい証拠は参加者の中に残す。適用例は、共有の決済ゲートウェイを置き換える架空の銀行グループである。構成は最小限から始め、必要だと示せた場合にだけ製品を加える。

## 文書を探す

1つの問いに、ガイドは1つだけ置く。詳細と理由は3列目にある。

| 目的 | 読むもの | 詳細 |
| --- | --- | --- |
| この資産を別の移行に再利用する | [再利用ガイド](./reuse.ja.md)：適否、要件、差し替えるもの、作り方、うまくいかなかったこと | [verigateアクセラレーター](../accelerator/README.ja.md)：単独で使えるツールキット。合格数がなぜ誤解を招くのかは、その[論文](../accelerator/docs/white-paper.ja.md)で説明する |
| 設計とそのトレードオフを評価する | [設計ガイド](./design.ja.md)：判断、再利用できる6つのパターン、監視と切り戻し、制限の強制の仕組み | [ADR](./adr/README.ja.md)、[実装アプローチの比較](./research/implementation-approach-comparison.ja.md)、[調査ノート](./research/README.ja.md)、[決済システムの過去事例](./research/payment-rail-cases.ja.md) |
| 何が求められているかを知る | [PRD](./prd.ja.md)：対象範囲、ユーザーストーリー、受入条件、合格線 | [対象範囲](./prd.ja.md#31-in-scope) |
| セキュリティとAIのリスクを確認する | [脅威モデル](./threat-model.ja.md) | [ADR索引](./adr/README.ja.md)のADR-I07、ADR-I08、ADR-I09 |
| 主張を使う前に確かめる | [証拠索引](./evidence/README.ja.md)：元の記録（`EV-*.json`） | [検証計画](./validation.ja.md)：手順、合格線、結果、[試験の資産の出どころ](./validation.ja.md#12-検証の資産はどこから来たか) |
| システムを動かす、配置する | [参照実装](../README.ja.md#ローカルで動かす) | [デプロイガイド](../infra/DEPLOY.ja.md) |
| 運用する、リリースする、リリースを取り消す | [運用ガイド](./operations.ja.md)：サービスレベル、担当、Runbook、試験の段階、リリース、データの保存期間、復旧 | [デプロイガイド](../infra/DEPLOY.ja.md) |
| エージェントを会社ごとに変える、IDEから実行する | [エージェントのハーネス](./agent-harness.ja.md) | [ADR-I10](./adr/ADR-I10_shared-copilot-sdk-harness.ja.md) |
| プロジェクト全体を初めて理解する | [対話型のガイド](https://ks6088ts-labs.github.io/verification-factory/ja/)：課題、銀行の用語、構成、シミュレーター、結果、開発の進め方、ファイルの地図 | ソースは[site/](../site/)にある。ここにある文書を説明するもので、上書きはしない |
| クラウドのアカウントなしで考え方を試す | [テナント設定の実験](../accelerator/docs/verification.ja.md#4-参加者ごとにその参加者の設定で判定する) | 正しいシステムでも、別の参加者の設定で判定すると不合格になることを示す |

### 図

構成の概要は[参照実装](../README.ja.md#アーキテクチャ)、図と依存関係・接続の解説は[インフラガイド](../infra/README.ja.md#依存関係と接続構成)にある。図は[tools/gen_diagrams.py](../tools/gen_diagrams.py)で生成する（[手順](../infra/README.ja.md#図の更新)）。図の中の「証跡」は、文書の「証拠」と同じ意味である。

[01 全体概要](./images/01-overview.ja.drawio.svg) · [02 行スタンプ](./images/02-bank-stamp.ja.drawio.svg) · [03 連合](./images/03-federation.ja.drawio.svg) · [04 ネットワークとセキュリティ](./images/04-network-security.ja.drawio.svg) · [05 IDとアクセス](./images/05-identity-access.ja.drawio.svg) · [06 監視・評価・運用](./images/06-observability-ops.ja.drawio.svg) · [07 CI/CD](./images/07-cicd-deploy.ja.drawio.svg) · [13 リソースの依存関係](./images/13-resource-dependencies.ja.drawio.svg) · [14 接続構成マップ](./images/14-connectivity-map.ja.drawio.svg)

[08 検証の実行](./images/08-flow-verification-run.ja.drawio.svg)（UC-01/02/03） · [09 証拠の確認とレシート](./images/09-flow-evidence-receipt.ja.drawio.svg)（UC-06） · [10 ウェーブの承認](./images/10-flow-cab-approval.ja.drawio.svg)（UC-04） · [11 監視](./images/11-flow-wave-monitoring.ja.drawio.svg)（UC-05） · [12 評価・分離・復元の検査](./images/12-flow-assurance-ops.ja.drawio.svg)

## 表記と限界

ほかの文書は、この節の内容を繰り返さず、ここへリンクする。

### 現在の状態（2026-12-27）

- 現行の設計は、2026-12-12、2026-12-25、2026-12-27に、Azure Japan Eastで端から端まで動いた。全体を測った2026-12-12と2026-12-27の回は、全体の判定が**fail**で、理由も記録している（[結果](./evidence/README.ja.md#現行版のazure再検証-2026-12-27)）。
- どの実行も、1つのアカウントが人のロールをすべて持っていた。そのため、人の間の職務分離は、Azureでは示せていない。
- AIを使う試験の優位は示せていない。試験数をそろえると、無作為に選んだ試験より劣った（[EV-HOLDOUT](./evidence/azure/EV-HOLDOUT.20261227.json)）。
- 2026-11-02の記録は古い版のものである。後の記録と組み合わせて、合格と主張してはならない。

### まだ示せていないこと

- **実際の銀行での結果。** データはすべて合成で、2行とも架空である。シミュレーションの結果から、実際の移行、復旧、監査の結果は分からない。
- **削減効果。** 人の工数は誰も測っていない。70%の削減と2,000万米ドルは、シナリオが掲げる目標である。
- **受理。** 人による通しのリハーサル、独立した受理、外部への公開は行っていない。申請者が古い版を録画したものはある。顧客の合意はない。

古い記録に含まれる既知の問題（安全性の確認、アクセスの判定、使用量の集計）は、[証拠索引](./evidence/README.ja.md)で説明している。

### 証拠の区分

| 区分 | 意味 |
| --- | --- |
| 与件 | シナリオが置く前提。結果ではない |
| 外部事実 | 一次資料で確認した事実。確認した範囲に限る。提供状況、機能、価格は、採用する前に確認し直す。公開URLのすべてを取得し直したわけではない |
| 提案、仮説 | 設計上の選択、目標、見積もり |
| 実測 | 条件、版、元の記録がそろった結果。[証拠索引](./evidence/README.ja.md)にあるものだけを実測と呼ぶ |
| 未確認、未実施 | 証拠がない。成功や0件と読み替えない |

## 構成と正本の順位

`docs/`直下のガイドは、それぞれ1つの問いに答える。各ディレクトリの役割は1つで、サブディレクトリは1段までとする。ファイルを増やす前に、その話題を扱う既存のガイドに書き足す。手順は、操作する対象の隣に置く。配置と図は[infra/](../infra/README.ja.md)、ツールキットは[accelerator/](../accelerator/README.ja.md)にある。

```text
docs/
├── README.md            # このページ：読み始める場所、用語、限界、優先順位、保守
├── prd.md               # 提案する製品要求と受入条件
├── design.md            # 判断、トレードオフ、再利用できるパターン、制限の強制の仕組み
├── threat-model.md      # 脅威、統制、試験
├── validation.md        # 手順、合格線、結果、試験の資産の出どころ
├── operations.md        # サービスレベル、Runbook、リリース、データの保存期間
├── reuse.md             # 別の移行への適用、作り方、知見
├── agent-harness.md     # 会社別に設定できるCopilot SDKハーネス
├── adr/                 # アーキテクチャ決定記録（ADR IDは固定。ファイル名の語幹は英語）
├── research/            # 実装アプローチ比較、一次資料の調査、過去事例
├── evidence/            # 実測の記録と生成される証拠索引（パス固定。コードが参照）
└── images/              # 生成されるアーキテクチャ図（パス固定。手で編集しない）
```

文書の内容が食い違う場合は、次の一覧で上にあるものが正しい。ガイドはこれらを説明するもので、優先することはない。

1. **要求と受入条件：** [PRD](./prd.ja.md)。アジア太平洋地域を対象とし、架空の2行と合成データを使う。
2. **設計の理由：** [比較調査](./research/implementation-approach-comparison.ja.md)と[ADR](./adr/README.ja.md)。ADRはIDで引用する。日本の参考シナリオや古い比較は、製品の要件ではない。
3. **証拠：** 手順は[検証計画](./validation.ja.md)、結果は[証拠索引](./evidence/README.ja.md)のJSON記録にある。

ADRの「設計採用」は、この提案の中での判断を指す。銀行、変更委員会、規制当局が承認したという意味ではない。

## ドキュメントの保守

[AGENTS.md](../AGENTS.md)と[文書用の指示](../.github/instructions/documentation.instructions.md)に従う。

- 英語の`.md`を正本とする。日本語の全文訳（`.ja.md`）も同じ変更で更新する。
- 公開文書から非公開の資料へリンクしない。公開は`make public-snapshot`だけで行う。
- 変更は`make docs-check`で確かめる。`tools/check_docs.py`、`tools/check_public.py`、`uv run python tools/evidence_index.py --check`を実行する。
- 証拠索引は`uv run python tools/evidence_index.py`で再生成する。手で編集しない。
