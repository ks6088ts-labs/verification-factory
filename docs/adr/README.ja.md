# ADR索引

[English](./README.md) | 日本語

このページは、システムがなぜこの設計になったのかを知りたい人のためのものである。すべてのアーキテクチャ決定記録（ADR）について、判断と状態を一覧にした。どれを開けばよいかがここで分かる。最初に読むのは、全体の方針を決めた[ADR-001](./ADR-001_minimum-configuration-centered-on-c.ja.md)がよい。版管理した試験キットを中心に小さな構成を作り、ほかの製品は、測定で必要性を示せた場合にだけ追加するという判断である。

**状態（2026-11-25）：** ここにあるのは、この提案の中での判断である。顧客が承認したことも、実装が終わったことも示さない。各状態の意味は[ADR-000](./ADR-000_decision-record-operating-rules.ja.md)、要件は[PRD](../prd.ja.md)にある。何を実行し、何をまだ示せていないかは[ドキュメント索引](../README.ja.md#表記と限界)にまとめている。

ADRのIDは変えない。ファイル名は古い版の判断を表していることがある。ファイル名と本文が食い違うときは、本文に従う。

## 共通の不変条件

次の規則は、すべてのADRで成り立つ。後続のADRはこれを前提とし、追加する点だけを記す。括弧内は、その規則を定めたADRである。

- **結果を左右するものは、すべて銀行のワーカーが持つ。** 状態、リース、予算、署名鍵、確定、判定の記録を持つのはワーカーだけである。ホステッドエージェント、サンドボックス、IDEブリッジは、どれも持たない（I02、I05、I08）。
- **エージェントは下書きだけを作る。** 結果は独立したオラクルが判定し、ワーカーが確定する前にもう一度検証する（I04）。
- **制限は、LLMの外にあるコードが強制する。** 制限とは、各エージェントの憲章（してよいことの定義）、型付きツール、SimPermit（訓練の許可証）の検査、オラクル、人が判断しなければならないゲートである。プロファイルやポリシーは、これらを厳しくすることしかできない（A03、I07）。
- **欠けているものや失敗したものは、合格にならない。** UnknownまたはIncompleteとして記録し、Passedにはしない。本番の資格情報や、決済への経路を持つ部品はない（E07）。
- **`accelerator/`は単独で成り立つ。** ファクトリーがこれに依存し、逆向きの依存はない（I12）。

## 判断一覧

以下の判断に出てくるA〜Eは、[ADR-001](./ADR-001_minimum-configuration-centered-on-c.ja.md)で比べた5つの案を指す。Aは集中マネージド、Bは行内エッジ、Cはコード管理、Dはローコード、Eは全面的ハイブリッドである。A1〜A5はエージェントの役割で、順に理解、変換テスト、訓練、監視、証拠を受け持つ。

| ADR | 判断 | 状態 |
| --- | --- | --- |
| [000](./ADR-000_decision-record-operating-rules.ja.md) | この記録の書き方と読み方、各状態の意味を定める | 設計採用 |
| [001](./ADR-001_minimum-configuration-centered-on-c.ja.md) | 案Cを土台に最小構成を作る。案Eへ必ず進むとはしない | 設計採用 |
| [A01](./ADR-A01_reject-centralized-hosted-agents.ja.md) | 銀行の詳細を中央に集めない。各行の中でエージェントをホストする案はI08で扱う | 不採用／I08で一部置き換え |
| [A02](./ADR-A02_domestic-models-and-capacity-billing.ja.md) | 国内で動くモデルを評価して選ぶ。予約容量（PTU）は別に判断する | 原則採用・版未定 |
| [A03](./ADR-A03_deterministic-guardrails-with-optional-apim.ja.md) | 権限と判定は、プロンプトではなくコードで強制する。APIゲートウェイ（APIM）は必要なときだけ加える | 原則採用・APIMはオプトイン |
| [B01](./ADR-B01_in-bank-infrastructure-when-justified.ja.md) | 行内の基盤は、国内PaaSでは要求を満たせない銀行だけで使う | 条件付き拡張 |
| [B02](./ADR-B02_verify-kits-at-consumption-optional-gitops.ja.md) | 試験キットは、使う前に各行が検証する。連合は銀行側へ書き込めない | 原則採用・GitOps任意 |
| [B03](./ADR-B03_in-bank-inference-by-suitability.ja.md) | 行内でモデルを動かすソフトウェアは、確認と評価で選ぶ。一般提供になったことだけを理由に選ばない | 条件付き拡張 |
| [C01](./ADR-C01_version-kits-rules-and-evaluations.ja.md) | キット、規則、評価を版管理する。中央のCIには合成した資産だけを渡す | 設計採用 |
| [C02](./ADR-C02_copilot-limited-to-nonconfidential-assets.ja.md) | 開発に使うCopilotには、許可された、機密でない資産だけを渡す | 原則採用・任意 |
| [C03](./ADR-C03_verify-kit-provenance-at-consumption.ja.md) | キットがどこでビルドされたかを、使う前に検証する。SLSA L3は、証拠がある場合にだけ名乗る | 原則採用・L3未実証 |
| [D01](./ADR-D01_copilot-studio-as-alternative.ja.md) | MVPはコードファーストで作る。Copilot Studio（ローコード）は代替案に残し、同じ条件で試す | 代替案 |
| [D02](./ADR-D02_teams-for-notifications-not-approval.ja.md) | Teamsは、通知と判断画面への入口に使ってよい。承認の記録には使わない | 条件付き拡張 |
| [D03](./ADR-D03_document-retention-when-required.ja.md) | 原本は各行の中に残す。保全のための製品は、要求がある場合にだけ加える | 条件付き拡張 |
| [E01](./ADR-E01_role-boundaries-before-products.ja.md) | 先に役割の境界を決め、製品は一つずつ別に判断する | 原則採用・拡張条件付き |
| [E02](./ADR-E02_per-bank-boundaries.ja.md) | ID、データ、APIの利用範囲を銀行ごとに分ける。本番のテナント分離は後で検証する | 原則採用・配置未確定 |
| [E03](./ADR-E03_saas-copilot-processing-boundaries.ja.md) | SaaSの機能ごとに、データをどこで処理するかを確認する。機密は審査なしに渡さない | 設計採用 |
| [E04](./ADR-E04_evaluation-gated-model-changes.ja.md) | モデル、プロンプト、ツールの変更は、固定した評価で審査してから受け入れる | 設計採用 |
| [E05](./ADR-E05_deterministic-cutover-monitoring.ja.md) | 切替は固定した規則で監視する。2つ目の監視は、改善を測定で示せた場合にだけ加える | 原則採用・拡張条件付き |
| [E06](./ADR-E06_evidence-gated-staged-rollout.ja.md) | PRDのG0〜G5の段階は、証拠がそろったときだけ進める | 設計採用 |
| [E07](./ADR-E07_single-decision-authority.ja.md) | 判断の正本を1つにし、通知や実行のゲートと分ける | 原則採用・統合任意 |
| [I01](./ADR-I01_python-uv-and-terraform-azd.ja.md) | システムはPython（uvで管理）で書き、Terraformとazdで配置する | 設計採用・実装済み |
| [I02](./ADR-I02_sql-persisted-state-graph-and-role-agents.ja.md) | 実行の各工程をSQLに保存し、中断しても再開できるようにする。エージェントの動かし方はI10が定める | 設計採用 |
| [I03](./ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.ja.md) | Regional Standardのモデルだけを使う。追加試験の暫定の既定は`hybrid:gpt-4.1-mini`で、固定した掃引の後にエージェントが探す（隠れ欠陥の発見率は0.75、その後は2回とも0.50）。未使用の欠陥では、0.05対0.31で無作為に負けた | 既定は再評価が必要・選定は停止中 |
| [I04](./ADR-I04_isolate-oracle-image-identity-auth.ja.md) | オラクルのコンテナーイメージ、ID、認証を分け、エージェントが正解を読めないようにする | 設計採用・Azureで越権拒否を確認 |
| [I05](./ADR-I05_keys-and-trust-under-enforced-private-networking.ja.md) | 鍵はAzure Resource Manager（ARM）で作り、公開鍵はKey Vaultから取得する。通信は閉域だけを使う | 設計採用・構築中に変更 |
| [I06](./ADR-I06_single-deterministic-monitor-batch-evaluation.ja.md) | 監視は1つだけ動かし、イベントをまとめて固定した規則で評価する | 2026-12-12にAzureのジョブで再実行・Azure SQLの経路は未測定 |
| [I07](./ADR-I07_opt-in-runtime-policy-as-code.ja.md) | 実行中のエージェントを制限するポリシーを、任意の機能として用意する。行動は、内容を含めずに記録する | 設計採用・ローカルでオプトイン、未配置 |
| [I08](./ADR-I08_in-bank-foundry-hosted-agents.ja.md) | A1・A2・A5を、任意で各行内のホステッドエージェントとして動かす。出力はワーカーが検証する | 設計採用・ローカルでオプトイン、未配置 |
| [I09](./ADR-I09_aca-sandboxes-for-drills-and-candidates.ja.md) | 訓練と、試験対象の変換プログラムを、任意でAzure Container Apps（ACA）の使い捨てサンドボックスで動かす | 条件付き拡張（プレビュー）・ローカルでオプトイン、未配置 |
| [I10](./ADR-I10_shared-copilot-sdk-harness.ja.md) | すべてのエージェントを1つのCopilot SDKランナーで動かす。IDEはMCPを経由して使う | 設計採用・ワーカーは2026-12-12にAzureで動作 |
| [I11](./ADR-I11_declarative-oracle-and-domain-packs.ja.md) | オラクルの規則を、コードではなくデータとして書く。以前の版の判定7,481件をすべて再現する | 設計採用・2026-12-12にAzureで動作 |
| [I12](./ADR-I12_self-contained-accelerator-one-way-dependency.ja.md) | アクセラレーターを自己完結させ、このプロジェクトなしでも使えるようにする | 設計採用・CIで強制、未公開 |

関連文書：[調査本編](../research/implementation-approach-comparison.ja.md)、[出典確認範囲](../research/README.ja.md)、[検証計画](../validation.ja.md)
