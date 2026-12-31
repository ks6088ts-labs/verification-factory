# ドキュメント索引

[English](./README.md) | 日本語

目的に合う文書を探すためのページです。証拠の区分、すべての文書に共通する限界、文書どうしの優先順位もここで定めています。システムの内容と動かし方を知りたい場合は、[参照実装](../README.ja.md)から読み始めてください。

この提案が対象にするのは、多数の参加者が一緒に進める移行です。切り替えの準備ができたかどうかは、参加者がそれぞれ証拠で示します。証拠づくりにはAIエージェントの手を借りられますが、本番の操作は一切させません。試験の合否は独立したルールベースの判定サービス（オラクル）が決め、各段階に進むかどうかは人が承認し、詳しい証拠は参加者の手元に残します。具体例には、共有の決済ゲートウェイを置き換える架空の銀行グループを使っています。構成は最小限から始め、製品を追加するのは必要だと示せた場合に限ります。

## 文書を探す

ガイドは1つの問いにつき1つです。詳しい内容や理由は、表の3列目の文書にあります。

| 目的 | 読むもの | 詳細 |
| --- | --- | --- |
| この資産を別の移行に再利用する | [再利用ガイド](./reuse.ja.md)：向き不向き、要件、差し替える部分、作り方、うまくいかなかった点 | 単独で使えるツールキットの[verigateアクセラレーター](../accelerator/README.ja.md)。合格数だけでは判断を誤る理由は、付属の[ホワイトペーパー](../accelerator/docs/white-paper.ja.md)で説明 |
| 設計とトレードオフを評価する | [設計ガイド](./design.ja.md)：設計判断、再利用できる6つのパターン、監視と切り戻し、制限を守らせる仕組み | [ADR](./adr/README.ja.md)、[実装アプローチの比較](./research/implementation-approach-comparison.ja.md)、[調査ノート](./research/README.ja.md)、[決済システムの過去事例](./research/payment-rail-cases.ja.md) |
| 要求事項を確認する | [PRD](./prd.ja.md)：対象範囲、ユーザーストーリー、受入条件、合格基準 | [対象範囲](./prd.ja.md#31-in-scope) |
| セキュリティとAIのリスクを確認する | [脅威モデル](./threat-model.ja.md) | [ADR索引](./adr/README.ja.md)のADR-I07、ADR-I08、ADR-I09 |
| 記載内容を引用する前に裏付けを取る | [証拠索引](./evidence/README.ja.md)：元の記録（`EV-*.json`） | [検証計画](./validation.ja.md)：手順、合格基準、結果、[試験に使う資産の出どころ](./validation.ja.md#12-検証用資産の出どころ) |
| システムを動かす、デプロイする | [参照実装](../README.ja.md#ローカルで動かす) | [デプロイガイド](../infra/DEPLOY.ja.md) |
| 運用する、リリースする、リリースを取り消す | [運用ガイド](./operations.ja.md)：サービスレベル、担当、Runbook、テストの段階、リリース、データの保存期間、復旧 | [デプロイガイド](../infra/DEPLOY.ja.md) |
| エージェントを会社に合わせて変える、IDEから実行する | [エージェントハーネス](./agent-harness.ja.md) | [ADR-I10](./adr/ADR-I10_shared-copilot-sdk-harness.ja.md) |
| 初めてプロジェクトの全体像をつかむ | [Web版のホワイトペーパー](https://ks6088ts-labs.github.io/verification-factory/ja/)：課題、既存の指針で足りない点、4つの境界のパターン、アーキテクチャ、証拠、トレードオフ、使いどころ、教訓 | ソースは[site/](../site/)。ここにある文書の解説であり、内容が食い違えば文書を優先 |
| クラウドのアカウントなしで考え方を試す | [テナント設定の実験](../accelerator/docs/verification.ja.md#4-参加者ごとにその参加者の設定で判定する) | 正しいシステムでも、別の参加者の設定で判定すると不合格になる例 |

### 図

アーキテクチャの概要は[参照実装](../README.ja.md#アーキテクチャ)で、各図の見方とリソースの依存関係・接続は[インフラガイド](../infra/README.ja.md#依存関係と接続構成)で説明しています。図は[tools/gen_diagrams.py](../tools/gen_diagrams.py)で生成します（[手順](../infra/README.ja.md#図の更新)）。図中の「証跡」は、文書でいう「証拠」と同じ意味です。

[01 全体概要](./images/01-overview.ja.drawio.svg) · [02 銀行スタンプ](./images/02-bank-stamp.ja.drawio.svg) · [03 連合](./images/03-federation.ja.drawio.svg) · [04 ネットワークとセキュリティ](./images/04-network-security.ja.drawio.svg) · [05 IDとアクセス](./images/05-identity-access.ja.drawio.svg) · [06 監視・評価・運用](./images/06-observability-ops.ja.drawio.svg) · [07 CI/CD](./images/07-cicd-deploy.ja.drawio.svg) · [13 リソースの依存関係](./images/13-resource-dependencies.ja.drawio.svg) · [14 接続構成マップ](./images/14-connectivity-map.ja.drawio.svg)

[08 検証の実行](./images/08-flow-verification-run.ja.drawio.svg)（UC-01/02/03） · [09 証拠の確認とレシート](./images/09-flow-evidence-receipt.ja.drawio.svg)（UC-06） · [10 ウェーブの承認](./images/10-flow-cab-approval.ja.drawio.svg)（UC-04） · [11 監視](./images/11-flow-wave-monitoring.ja.drawio.svg)（UC-05） · [12 評価・分離・復元の検査](./images/12-flow-assurance-ops.ja.drawio.svg)

## 表記と限界

ほかの文書では以下の内容を繰り返さず、この節へリンクしています。

### 現在の状態（2026-12-31）

- 現行の設計は、2026-12-12、2026-12-25、2026-12-27、2026-12-31にAzure Japan Eastで最初から最後まで動作しました。ただし、検証一式を通して実施した2026-12-12、2026-12-27、2026-12-31の総合判定は**fail**です。理由も記録しています（[結果](./validation.ja.md#9-結果と完了判断)）。2026-12-31の理由は、アクセスの検査で判定不能が1件あったことだけで、銀行の実行30件はすべて期待どおりの判定に達しました。
- どの実行でも、人が担うロールをすべて1つのアカウントに割り当てていました。そのため、担当者間の職務分離はAzure上ではまだ示せていません。
- AIを使った試験の効果は、モデルによって変わります。新しい欠陥20件を同じ試験数で比べると、検出率は`gpt-6.3-astra`が95%、無作為な選択が89%、`gpt-4.1-mini`が8%でした。`gpt-4.1-mini`は平均6.5件で試験をやめており、同じ件数の無作為な選択なら23%です（[EV-HOLDOUT](./evidence/azure/EV-HOLDOUT.20261231.json)）。無作為な選択との差は5.7ポイント（95%区間0.7〜10.8、[EV-ANALYSIS](./evidence/local/EV-ANALYSIS.json)）で、事前に定めた10ポイントに届かないため、優位性は示せていません。Azure内で別の欠陥40件を使った比較でも、52%対50%で優位性は示せませんでした。この比較では、200回中83回がモデルへの要求の拒否で止まっています。拒否のなかった欠陥22件では88%対82%でしたが、これは実行後に選んだ見方です（[EV-ANALYSIS-AZURE](./evidence/local/EV-ANALYSIS-AZURE.json)）。同じく実行後に選んだ、5つのモデルのすべてが試験できた欠陥10件では、検出率がモデルによって16〜90%、無作為な選択は89%でした（[比較](./validation.ja.md#aiの結果とまとめるとモデルの大きな違いが隠れる)）。
- 2026-12-31から、既定のモデルは`gpt-6.3-astra`です。要求はAPACデータゾーン内のどこでも処理される可能性があるため、使えるのは合成データだけで、HG-RESは満たしません。Azureでは、通し試験を5回実施しました（[第4回](./validation.ja.md#第4回2026-12-31azure)、[ADR-I03](./adr/ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.ja.md)）。
- 2026-11-02の記録は古い版のものです。後の記録と組み合わせて合格を主張しないでください。

### まだ示せていないこと

- 実際の銀行での結果：データはすべて合成で、登場する2つの銀行も架空です。シミュレーションの結果から、実際の移行、復旧、監査がどうなるかは分かりません。
- 削減効果：人の工数は未測定です。70%の削減と2,000万米ドルという数字は、シナリオに書かれた目標にすぎません。
- 受理：人が参加する通しのリハーサル、第三者による受理、外部への公開は、いずれも行っていません。依頼者が古い版を録画したものはあります。顧客の合意も得ていません。

古い記録には、安全性の確認、アクセスの判定、使用量の集計に既知の問題があります。詳しくは[証拠索引](./evidence/README.ja.md)を参照してください。

### 証拠の区分

| 区分 | 意味 |
| --- | --- |
| 与件 | シナリオが置いている前提。結果ではない |
| 外部事実 | 一次資料で確認した事実。有効なのは確認した範囲だけで、提供状況、機能、価格は採用前に再確認が必要。公開URLをすべて取得し直したわけではない |
| 提案、仮説 | 設計上の選択、目標、見積もり |
| 実測 | 条件、版、元の記録がそろった結果。[証拠索引](./evidence/README.ja.md)に載っているものだけを実測と呼ぶ |
| 未確認、未実施 | 証拠がない状態。成功や0件と読み替えない |

## 文書の構成と優先順位

`docs/`直下のガイドは、それぞれ1つの問いに答えます。ディレクトリの役割も1つずつに絞り、サブディレクトリは1段までにしています。新しい話題は、ファイルを増やす前に、まず既存のガイドに書き足せないか検討してください。手順書は操作対象の近くに置く方針で、デプロイと図は[infra/](../infra/README.ja.md)、ツールキットは[accelerator/](../accelerator/README.ja.md)にあります。

```text
docs/
├── README.md            # このページ：読み始める場所、用語、限界、優先順位、保守
├── prd.md               # 提案する製品要求と受入条件
├── design.md            # 判断、トレードオフ、再利用できるパターン、制限の強制の仕組み
├── threat-model.md      # 脅威、統制、試験
├── validation.md        # 手順、合格基準、結果、試験の資産の出どころ
├── operations.md        # サービスレベル、Runbook、リリース、データの保存期間
├── reuse.md             # 別の移行への適用、作り方、知見
├── agent-harness.md     # 会社別に設定できるCopilot SDKハーネス
├── adr/                 # アーキテクチャ決定記録（ADR IDは固定。ファイル名の語幹は英語）
├── research/            # 実装アプローチ比較、一次資料の調査、過去事例
├── evidence/            # 実測の記録と生成される証拠索引（パス固定。コードが参照）
└── images/              # 生成される構成図（*.drawio.svg。手で編集しない）、画面画像、READMEのカバー画像（パス固定）
```

文書の内容が食い違う場合は、次の一覧で上にあるものを正とします。ガイドはこれらの文書を解説するもので、優先されることはありません。

1. 要求と受入条件：[PRD](./prd.ja.md)。アジア太平洋地域を対象に、架空の2つの銀行と合成データを使います。
2. 設計の理由：[比較調査](./research/implementation-approach-comparison.ja.md)と[ADR](./adr/README.ja.md)。ADRはIDで引用します。日本の参考シナリオや以前の比較は、製品の要件ではありません。
3. 証拠：手順は[検証計画](./validation.ja.md)、結果は[証拠索引](./evidence/README.ja.md)のJSON記録にあります。

ADRに「設計採用」とあるのは、この提案の中で採用を決めたという意味です。銀行、変更委員会、規制当局の承認を得たわけではありません。

## ドキュメントの保守

[AGENTS.md](../AGENTS.md)と[文書用の指示](../.github/instructions/documentation.instructions.md)に従ってください。

- 正本は英語の`.md`です。変更するときは、日本語の全文訳（`.ja.md`）も同時に更新します。
- 公開文書から非公開の資料へはリンクしません。公開には必ず`make public-snapshot`を使います。
- 変更したら`make docs-check`で確認します。このコマンドは、固定したISO 20022のスキーマがなければダウンロードしたうえで、`tools/check_docs.py`、`tools/analyze_holdout.py --check`、`tools/check_public.py`、`uv run python tools/evidence_index.py --check`を実行します。
- 証拠索引は手で編集せず、`uv run python tools/evidence_index.py`で再生成します。
