# ADR索引

[English](./README.md) | 日本語

システムがなぜ現在の設計になっているのかを知りたい方に向けて、すべてのアーキテクチャ決定記録（ADR）の判断と状態を一覧にしています。読みたいADRを探す入口として使ってください。初めて読む場合は、全体の方針を決めた[ADR-001](./ADR-001_minimum-configuration-centered-on-c.ja.md)から始めることをお勧めします。版管理した試験キットを中心に小さな構成を作り、ほかの製品は必要性を測定で確認できた場合にだけ追加する、という判断をまとめたものです。

掲載しているのは2026-11-25時点の状態で、いずれもこの提案の中での判断です。顧客の承認を得たことや、実装が済んだことを示すものではありません。状態の意味は[ADR-000](./ADR-000_decision-record-operating-rules.ja.md)、要件は[PRD](../prd.ja.md)を参照してください。実行済みの内容と、まだ示せていない内容は[ドキュメント索引](../README.ja.md#表記と限界)にまとめています。

ADRのIDは変更しません。ファイル名には古い版の判断が残っている場合があるため、本文と食い違うときは本文を優先してください。

## 共通の不変条件

次の規則は、すべてのADRに共通します。後続のADRはこれらを前提とし、追加する内容だけを記載しています。括弧内は、規則を定めたADRです。

- 状態、リース、予算、署名鍵、確定処理、判定の記録など、結果を左右するものはすべて銀行のワーカーが管理します。ホステッドエージェント、サンドボックス、IDEブリッジには、いずれも持たせません（I02、I05、I08）。
- エージェントが作るのは下書きだけです。結果は独立したオラクルが判定し、ワーカーが確定前にもう一度検証します（I04）。
- エージェントへの制限は、LLMの外にあるコードで強制します。具体的には、各エージェントに許す操作を定めた憲章、型付きツール、SimPermit（訓練の許可証）の検査、オラクル、人の判断を必須とするゲートです。プロファイルやポリシーでできるのは、これらの制限を厳しくすることだけです（A03、I07）。
- 欠けているものや失敗したものは、合格として扱いません。PassedではなくUnknownまたはIncompleteとして記録します。また、本番の資格情報や決済への経路は、どの部品にも与えません（E07）。
- `accelerator/`は単独で成り立ちます。ファクトリーが`accelerator/`に依存することはあっても、逆向きの依存はありません（I12）。

## 判断一覧

表中のA〜Eは、[ADR-001](./ADR-001_minimum-configuration-centered-on-c.ja.md)で比較した5つの案を指します。Aは集中マネージド、Bは銀行内エッジ、Cはコード管理、Dはローコード、Eは全面的ハイブリッドです。A1〜A5はエージェントの役割で、順に理解、変換試験、訓練、監視、証拠を担当します。

| ADR | 判断 | 状態 |
| --- | --- | --- |
| [000](./ADR-000_decision-record-operating-rules.ja.md) | ADRの書き方と読み方、各状態の意味を定める | 設計採用 |
| [001](./ADR-001_minimum-configuration-centered-on-c.ja.md) | 案Cを土台に最小構成を作る。案Eへの移行は必須としない | 設計採用 |
| [A01](./ADR-A01_reject-centralized-hosted-agents.ja.md) | 銀行の詳細情報は中央に集めない。エージェントを各銀行内でホストする案はI08で扱う | 不採用／I08で一部置き換え |
| [A02](./ADR-A02_domestic-models-and-capacity-billing.ja.md) | モデルは、国内で動くものを評価して選ぶ。予約容量（PTU）を使うかどうかは別に判断する | 原則採用・版未定 |
| [A03](./ADR-A03_deterministic-guardrails-with-optional-apim.ja.md) | 権限と判定は、プロンプトではなくコードで強制する。APIゲートウェイ（APIM）は必要な場合にだけ加える | 原則採用・APIMはオプトイン |
| [B01](./ADR-B01_in-bank-infrastructure-when-justified.ja.md) | 銀行内の基盤は、国内PaaSでは要求を満たせない銀行に限って使う | 条件付き拡張 |
| [B02](./ADR-B02_verify-kits-at-consumption-optional-gitops.ja.md) | 試験キットは、各銀行が使用前に検証する。連合から銀行側へは書き込めない | 原則採用・GitOps任意 |
| [B03](./ADR-B03_in-bank-inference-by-suitability.ja.md) | 銀行内でモデルを動かすソフトウェアは、適合性の確認と評価で選ぶ。一般提供になったことだけを理由に選ばない | 条件付き拡張 |
| [C01](./ADR-C01_version-kits-rules-and-evaluations.ja.md) | キット、規則、評価を版管理する。中央のCIに渡すのは合成した資産だけにする | 設計採用 |
| [C02](./ADR-C02_copilot-limited-to-nonconfidential-assets.ja.md) | 開発に使うCopilotに渡すのは、許可された、機密でない資産だけにする | 原則採用・任意 |
| [C03](./ADR-C03_verify-kit-provenance-at-consumption.ja.md) | キットがどこでビルドされたかを使用前に検証する。SLSA L3を名乗るのは、証拠がある場合だけにする | 原則採用・L3未実証 |
| [D01](./ADR-D01_copilot-studio-as-alternative.ja.md) | MVPはコードファーストで作る。Copilot Studio（ローコード）は代替案として残し、採用時は同じ条件で試す | 代替案 |
| [D02](./ADR-D02_teams-for-notifications-not-approval.ja.md) | Teamsは通知と判断画面への入口に使える。承認の記録には使わない | 条件付き拡張 |
| [D03](./ADR-D03_document-retention-when-required.ja.md) | 原本は各銀行内に残す。保全用の製品は、要求がある場合にだけ加える | 条件付き拡張 |
| [E01](./ADR-E01_role-boundaries-before-products.ja.md) | 役割の境界を先に決め、製品は1つずつ個別に判断する | 原則採用・拡張は条件付き |
| [E02](./ADR-E02_per-bank-boundaries.ja.md) | ID、データ、APIの利用範囲を銀行ごとに分ける。本番のテナント分離は後で検証する | 原則採用・配置未確定 |
| [E03](./ADR-E03_saas-copilot-processing-boundaries.ja.md) | データの処理場所をSaaSの機能ごとに確認する。機密データは審査なしに渡さない | 設計採用 |
| [E04](./ADR-E04_evaluation-gated-model-changes.ja.md) | モデル、プロンプト、ツールの変更は、固定した評価で審査してから受け入れる | 設計採用 |
| [E05](./ADR-E05_deterministic-cutover-monitoring.ja.md) | 切り替えは固定した規則で監視する。2つ目の監視は、改善を測定で示せた場合にだけ加える | 原則採用・拡張は条件付き |
| [E06](./ADR-E06_evidence-gated-staged-rollout.ja.md) | PRDのG0〜G5の段階は、証拠がそろった場合にだけ進める | 設計採用 |
| [E07](./ADR-E07_single-decision-authority.ja.md) | 判断の正本を1つにし、通知や実行ゲートと分ける | 原則採用・統合は任意 |
| [I01](./ADR-I01_python-uv-and-terraform-azd.ja.md) | システムはPython（uvで管理）で書き、Terraformとazdで配置する | 設計採用・実装済み |
| [I02](./ADR-I02_sql-persisted-state-graph-and-role-agents.ja.md) | 実行の各工程をSQLに保存し、中断しても再開できるようにする。エージェントの動かし方は、現在はI10で定める | 設計採用 |
| [I03](./ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.ja.md) | モデルは固定した評価で選ぶ。既定はAPACデータゾーンの`gpt-6.3-astra`（合成データ専用）で、国内のモデルに戻す設定もある。固定スイープの後にエージェントが探索する。未使用の欠陥の検出率は、エージェントが0.95、無作為が0.89で、必要な差の0.10に届かない。gpt-4.1-miniでは0.08だった | 既定は2026-12-31に採用・同じ日にAzureで実行・選定は停止中 |
| [I04](./ADR-I04_isolate-oracle-image-identity-auth.ja.md) | オラクルのコンテナイメージ、ID、認証を分け、エージェントが正解を読めないようにする | 設計採用・権限外アクセスの拒否をAzureで確認 |
| [I05](./ADR-I05_keys-and-trust-under-enforced-private-networking.ja.md) | 鍵はAzure Resource Manager（ARM）で作り、公開鍵はKey Vaultから取得する。通信には閉域だけを使う | 設計採用・構築中に変更 |
| [I06](./ADR-I06_single-deterministic-monitor-batch-evaluation.ja.md) | 監視は1つだけ動かし、固定した規則でイベントをまとめて評価する | 2026-12-12にAzureのジョブで再実行・Azure SQLの経路は未測定 |
| [I07](./ADR-I07_opt-in-runtime-policy-as-code.ja.md) | 実行中のエージェントを制限するポリシーを、任意の機能として用意する。エージェントの行動は、内容を含めずに記録する | 設計採用・オプトインとしてローカル実装、未配置 |
| [I08](./ADR-I08_in-bank-foundry-hosted-agents.ja.md) | A1、A2、A5を、各銀行内のホステッドエージェントとしても動かせるようにする（任意）。その場合も出力はワーカーが検証する | 設計採用・オプトインとしてローカル実装、未配置 |
| [I09](./ADR-I09_aca-sandboxes-for-drills-and-candidates.ja.md) | 訓練と試験対象の変換プログラムを、Azure Container Apps（ACA）の使い捨てサンドボックスでも動かせるようにする（任意） | 条件付き拡張（プレビュー）・オプトインとしてローカル実装、未配置 |
| [I10](./ADR-I10_shared-copilot-sdk-harness.ja.md) | すべてのエージェントを1つのCopilot SDKランナーで動かす。IDEからはMCP経由で使う | 設計採用・ワーカーは2026-12-12にAzureで動作 |
| [I11](./ADR-I11_declarative-oracle-and-domain-packs.ja.md) | オラクルの規則を、コードではなくデータとして書く。以前の版の判定7,481件をすべて再現する | 設計採用・2026-12-12にAzureで動作 |
| [I12](./ADR-I12_self-contained-accelerator-one-way-dependency.ja.md) | アクセラレーターを自己完結させ、このプロジェクトがなくても使えるようにする | 設計採用・CIで強制、未公開 |

関連文書：[調査本編](../research/implementation-approach-comparison.ja.md)、[出典確認範囲](../research/README.ja.md)、[検証計画](../validation.ja.md)
