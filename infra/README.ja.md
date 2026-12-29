# infra — Terraform 構成とアーキテクチャ図

[English](./README.md) | 日本語

`azd provision` が適用する Terraform（azurerm／azapi／azuread）。Azure Japan East の 1 リソースグループに、架空 2 行の行スタンプ、連合コントロールプレーン、閉域ネットワーク、国内 AI、監視、評価 Job を作る。データは合成のみで、本番決済への経路は作らない。デプロイするには [DEPLOY.ja.md](./DEPLOY.ja.md) に従う。

![全体概要](../docs/images/01-overview.ja.drawio.svg)

次の 2 つの図は、下のすべてのファイルにまたがる。[13 リソースの依存関係](../docs/images/13-resource-dependencies.ja.drawio.svg)は azd と Terraform がリソースを作る順序とその理由を、[14 接続構成マップ](../docs/images/14-connectivity-map.ja.drawio.svg)はすべての接続の経路・プロトコル・ID・ロールを示す。[依存関係と接続構成](#依存関係と接続構成)を参照。

## ファイルと図の対応

| ファイル | 主なリソース | 図 |
| --- | --- | --- |
| [main.tf](./main.tf) | リソースグループ、Log Analytics、App Insights、ACR、VNet（snet-cae／snet-pe）、NSG、Private DNS ×7、Container Apps 環境、Azure Policy（許可リージョン、Global／Data Zone デプロイ拒否） | [01](../docs/images/01-overview.ja.drawio.svg)・[04](../docs/images/04-network-security.ja.drawio.svg) |
| [modules/bank_stamp/main.tf](./modules/bank_stamp/main.tf) | 行ごとの SQL、Storage（Blob・Queue `runs`）、Key Vault と署名鍵、Private Endpoint、ポータル、オラクル、ワーカー Job、Easy Auth、RBAC、診断設定 | [02](../docs/images/02-bank-stamp.ja.drawio.svg) |
| [federation.tf](./federation.tf) | `module "bank"`（`for_each = var.banks`）、連合 SQL、連合ポータル、監視エンジン、Easy Auth、リダイレクト URI | [03](../docs/images/03-federation.ja.drawio.svg) |
| [identity.tf](./identity.tf) | UAMI（行 app／oracle、オプトインの行 worker、fed、eval）、オプトインのSQL管理者グループ、AcrPull・Metrics Publisher、Entra アプリ登録、アプリロール、ロール割り当て | [05](../docs/images/05-identity-access.ja.drawio.svg) |
| [ai.tf](./ai.tf) | AI Services（gpt-4.1-mini／gpt-4o、Regional Standard）、Private Endpoint、OpenAI User ロール | [01](../docs/images/01-overview.ja.drawio.svg)・[04](../docs/images/04-network-security.ja.drawio.svg) |
| [ai_gateway.tf](./ai_gateway.tf) | オプトイン専用：APIM StandardV2 の AI ゲートウェイ（委任サブネット、Gateway のプライベートエンドポイント、Entra トークン検証、トークン上限・メトリクス）と Defender for AI のプラン | [01](../docs/images/01-overview.ja.drawio.svg)・[04](../docs/images/04-network-security.ja.drawio.svg)（破線） |
| [agents.tf](./agents.tf) | オプトインのみ：銀行ごとのFoundryプロジェクト（ホステッドA1・A2・A5）、エージェント用サブネットとネットワーク注入、銀行ごとのサンドボックスグループ、RBAC、Prompt ShieldsのRAIポリシー | [01](../docs/images/01-overview.ja.drawio.svg)（破線。サンドボックスは図示なし、下記参照） |
| [hosted-agents/azure.yaml](./hosted-agents/azure.yaml) | オプトインのみ：3つのホステッドエージェントを `azd ai agent` で配置する銀行ごとのazdテンプレート | — |
| [tests/opt_in.tftest.hcl](./tests/opt_in.tftest.hcl) | モックproviderによる `terraform test`：オプトインのリソースは既定ですべて存在せず、全オプションを同時に有効にしてもplanできる | — |
| [monitoring.tf](./monitoring.tf) | Action Group、ログアラート6種（cutover-hold／security-denied と、サービスレベルの api-slow／api-errors／work-stopped／monitor-silent）、Workbook、予算 | [06](../docs/images/06-observability-ops.ja.drawio.svg) |
| [ops.tf](./ops.tf) | ops Storage（`eval-results`）、評価 Job、運用 Job（probe-a／restore-a と、一時的な SQL データベースで監視を再生する monbench）、GitHub OIDC 用 UAMI と連携資格情報 | [06](../docs/images/06-observability-ops.ja.drawio.svg)・[07](../docs/images/07-cicd-deploy.ja.drawio.svg) |
| [variables.tf](./variables.tf)・[outputs.tf](./outputs.tf)・[main.tfvars.json](./main.tfvars.json) | 入力（行、モデル、予算、OPERATOR_IP など）と azd へ渡す出力 | — |
| [DEPLOY.ja.md](./DEPLOY.ja.md) | デプロイの手順：設定、ローカルまたはリモートの Terraform state、削除、トラブルシューティング | — |
| [provider.conf.json](./provider.conf.json) | オプトインのリモート Terraform 状態に使うバックエンド設定のテンプレート（[DEPLOY.ja.md の 4 節](./DEPLOY.ja.md#4-リモートの-terraform-state-でデプロイする)） | — |
| [default_tags.json](./default_tags.json) | デプロイするすべての Azure リソースに付ける既定のタグ（下記） | — |

## 既定のタグ

このシナリオでデプロイするすべての Azure リソースに付けるタグ（`owner`、`SecurityControl`、`CostControl`）は [default_tags.json](./default_tags.json) だけで定義します。値を変えるときはこのファイルを編集すれば全リソースへ一括で反映されます。`.tf` ファイルやスクリプトに値を重複して書かないでください。

- Terraform は [main.tf](./main.tf) でこのファイルを `local.default_tags` として読み込みます。`local.tags` はその上にシナリオ固有のタグ（`azd-env-name`、`workload`、`data`）を merge したもので、タグを付けられるリソースはすべて `tags = local.tags` か `merge(local.tags, …)` を指定し、行スタンプには `var.tags` として渡します。既存リソースのタグは次回の `azd provision` で更新されます。
- [tfstate.sh](../scripts/azd/tfstate.sh) の `bootstrap` は、リモート状態用のリソースグループとストレージアカウントを作成するときに同じタグを付け、既存の場合は他のタグを消さずに merge します。スクリプトは 1 行に 1 組の `"key": "value"` を読むため、ファイルは文字列値だけのフラットな形式に保ってください。
- タグを付けないもの: ARM に `tags` プロパティがないリソース種別（ロール割り当て、サブネット、診断設定、Container Apps の認証設定、APIM の API とロガー、モデルデプロイ、予算、ポリシー定義と割り当て、Defender の価格設定）、Entra ID のオブジェクト、Key Vault のキー。キーは作成要求で既存キーが更新されないため、タグを付けると毎回の plan で差分として残ります。
- [test_infra_tags.py](../tests/test_infra_tags.py) は、新しいリソースに `tags` がなくタグを付けられない種別の一覧にもない場合や、タグが `local.tags` から始まっていない場合に失敗します。

## デプロイ

デプロイの手順は [DEPLOY.ja.md](./DEPLOY.ja.md) にあり、[deploy.sh](../scripts/azd/deploy.sh) が実行する。前提条件、[1 か所にまとめたすべての設定](./DEPLOY.ja.md#2-デプロイ設定すべての入力を-1-か所に)、[ローカル](./DEPLOY.ja.md#3-ローカルの-terraform-state-でデプロイする)またはオプトインの Azure Blob Storage の[リモート Terraform state](./DEPLOY.ja.md#4-リモートの-terraform-state-でデプロイする) によるデプロイ、[デモ用の単独利用者の免除](./DEPLOY.ja.md#24-デモ用の単独利用者の免除デモ専用)、削除、["already exists" の切り分け](./DEPLOY.ja.md#71-azd-provision-の-already-exists)を扱う。

## ガバナンスの追加機能（オプトイン）

3 つのガバナンスの追加機能は、azd 環境で設定しない限り無効である。既存の統制を締める方向にだけ働き、権限を与えることはない。理由は ADR-I07・ADR-A03 を参照。

| azd 環境変数 | 値 | 効果 |
| --- | --- | --- |
| `FACTORY_RUNTIME_POLICY` | `""`（無効）、`default` | エージェントが同梱の実行時ポリシーを強制する。モデルとツールの境界で、拒否・エスカレーション・マスキング・警告を行う。ポリシーが不正なら事前確認で実行を止める |
| `AI_GATEWAY` | `""`（無効）、`apim`、続いて `apim-private` | APIM StandardV2 のゲートウェイを作成し、`AOAI_ENDPOINT` をそこへ向ける。APIM はプライベートエンドポイントが存在してからでないと公開アクセスを無効にできないため、まず `apim` で、次に `apim-private` でもう一度プロビジョニングする |
| `DEFENDER_FOR_AI` | `""`（無効）、`on` | Defender for AI の脅威保護を有効にする。**サブスクリプション全体に適用されるプランであり、`azd down` でサブスクリプション全体が Free に戻る。** 専用のサブスクリプションでだけ使う |

値は[デプロイ設定ファイル](./DEPLOY.ja.md#21-設定ファイル)で設定する。`AI_GATEWAY` の 2 回目のプロビジョニングは [DEPLOY.ja.md の 5.3 節](./DEPLOY.ja.md#53-オプトイン機能の追加手順)にある。

- これらは `terraform validate`／tflint とローカル試験でしか確認していない。このリポジトリでは配置も計測もしておらず、APIM StandardV2 の費用は予算の数字に含めていない。
- ゲートウェイは、プラットフォームのマネージド ID からの Entra トークンだけで呼び出し元を認証し、自身のマネージド ID でモデルを呼び出す。要求・応答の本文はログに残さない。ゲートウェイでの Content Safety は構成していない。
- ゲートウェイが見るのはモデル通信であり、ツール呼び出しは見えない。ツール呼び出しは charter と実行時ポリシーで統制する。
- 実行時ポリシーの拒否とエスカレーションの判断（`policy.decision` イベント）は、[monitoring.tf](./monitoring.tf) の既存のログアラート `security-denied` に集計される。

## エージェント実行基盤の選択肢（オプトイン）

これらは、エージェントがどこで誰として動くかを変えるが、誰が判断するかは変えない。ワーカーが引き続きすべての下書きを再検証し、状態を持ち、証跡に署名する。azd環境で設定しない限り無効である。理由はADR-I08、ADR-I09、[脅威モデル](../docs/threat-model.ja.md)を参照。

| azd 環境変数 | 値 | 効果 |
| --- | --- | --- |
| `WORKER_IDENTITY` | `""`（無効）、`split` | 銀行ごとのワーカーに固有のマネージドIDを与える（キュー処理、証跡署名、オラクル呼び出し）。ポータルはキュー投入、受領書署名、ジョブ起動を保つ。両者ともSQLが必要なため、SQLのEntra管理者は2つのIDからなるセキュリティグループになる。デプロイ担当者がEntraセキュリティグループを作成できる必要がある。鍵単位の署名権限は両モードで適用される |
| `AGENT_HOST` | `""`（無効）、`foundry-hosted` | AIアカウントのプロジェクト管理を有効にし、銀行ごとに `proj-<bank>` を作り、エージェントの送信を `snet-agents`（同じインターネット拒否NSG）へ注入し、ワーカーに自行プロジェクトだけの `Azure AI User` を付与する。以後、ワーカーはホステッドA1・A2・A5を呼ぶ |
| `HOSTED_AGENT_PRINCIPALS` | `<bank>:<a1\|a2\|a5>:<client_id>:<principal_id>;…` | エージェント配置後に設定する。各エージェントへのモデルアクセス、当該銀行のA2だけへのオラクルアクセス、非人間プリンシパルとしての登録 |
| `DRILL_HOST` | `""`（無効）、`aca-sandbox` | 環境にリンクしたサンドボックスグループを銀行ごとに作り（プレビュー）、当該銀行のワーカーだけに `Container Apps SandboxGroup Data Owner` を付与する |
| `SANDBOX_DISK_IMAGE` | ディスクイメージID | 配置後に固定したアプリイメージのダイジェストから作るサンドボックスのディスクイメージ。ないと事前検査が実行を止める |
| `MODEL_GUARDRAILS` | `""`（無効）、`prompt-shields` | すべてのモデルデプロイに遮断型のRAIポリシー（脱獄、間接攻撃、有害カテゴリ） |

値は[デプロイ設定ファイル](./DEPLOY.ja.md#21-設定ファイル)で設定する。ホステッドエージェントの配置（[hosted-agents](./hosted-agents/azure.yaml)から、銀行ごとに1つのazd環境）、`HOSTED_AGENT_PRINCIPALS`、サンドボックスのディスクイメージは、[DEPLOY.ja.mdの5.3節](./DEPLOY.ja.md#53-オプトイン機能の追加手順)の追加手順で行う。

- `terraform validate`、tflint、`terraform test`（モックprovider）でしか確認していない。このリポジトリでは配置も測定もしておらず、費用は予算の数字に含めていない。
- **Azureで使う前の既知の不足：**
  - ワーカーは地域のサンドボックスデータプレーン（`management.<region>.azuredevcompute.io`）へ到達する必要があるが、NSGのサービスタグ許可リストでは足りない。
  - ホステッドA2は `snet-agents` から銀行の内部オラクルを名前解決し到達する必要がある（Container Appsの内部DNSはここでは用意していない）。到達できなくても、ワーカーはすべての計画を自行オラクルで再実行する。
  - 既存のAIアカウントでネットワーク注入やプロジェクト管理を有効にすると、アカウントの置き換えが起きる可能性がある。
  - ホステッドエージェントのセッション状態とサンドボックスのデータプレーンのHG-RES上の所在はUnknownである。
- 鍵単位の署名（既定）への変更により、次回のプロビジョニングでKey Vault全体の `Key Vault Crypto User` 割り当てが、鍵スコープの2つの割り当てに置き換わる。

## 図の見方

各図は、色分けしたゾーン、番号付きの解説、凡例で構成している。ゾーンの色は、GitHub＝灰、Entra・人＝紫、Bank-A＝青、Bank-B＝青緑、連合＝橙、共有基盤・ID＝緑、監視・評価＝黄、AI＝マゼンタ、ネットワーク＝灰青、ガードレール・禁止＝赤。線の種類（処理の流れ、データ、レシート、認証、AI、テレメトリ、デプロイ、拒否）は各図の凡例で示す。

### 02 行スタンプ（modules/bank_stamp）

![行スタンプ詳細](../docs/images/02-bank-stamp.ja.drawio.svg)

### 03 連合コントロールプレーン（federation.tf）

![連合コントロールプレーン詳細](../docs/images/03-federation.ja.drawio.svg)

### 04 ネットワークとセキュリティ（main.tf・ai.tf）

![ネットワークとセキュリティ](../docs/images/04-network-security.ja.drawio.svg)

### 05 ID とアクセス（identity.tf）

![ID とアクセス](../docs/images/05-identity-access.ja.drawio.svg)

### 06 監視・評価・運用（monitoring.tf・ops.tf）

![監視・評価・運用](../docs/images/06-observability-ops.ja.drawio.svg)

### 07 CI/CD とデプロイ（GitHub Actions・azd・Terraform）

![CI/CD とデプロイ](../docs/images/07-cicd-deploy.ja.drawio.svg)

## 依存関係と接続構成

この 2 つの図は、すべての Terraform ファイルと azd のフックを対象にする。コードから描いた設計図であり、デプロイの証拠ではない。

### 13 リソースの依存関係（azd のフックとすべての .tf）

列は作成順に並ぶ。太い矢印は明示的な `depends_on` や待機、細い矢印は他のリソースの値の参照を表す。破線はオプトインである。番号付きの解説で、各順序の理由を説明する。ポリシーはモデル配置の前、NSG は Container Apps 環境の前、DNS リンクと AcrPull はアプリの前に作り、AI の Private Endpoint は最後に作る。module.bank と連合の間で依存の循環を避ける方法、オプトインの 2 回目の provision、名前の再利用も扱う。

![リソースの依存関係と作成順](../docs/images/13-resource-dependencies.ja.drawio.svg)

### 14 接続構成マップ（すべての .tf）

誰が何に接続するかを示す。経路は外部 ingress、内部 ingress、Private Endpoint とその Private DNS ゾーン、NSG のサービスタグである。図は Bank-A を描き、Bank-B も同じ構成である。番号付きの接続表には、接続ごとのプロトコルとポート、経路、ID、認可（RBAC またはアプリロール）、定義しているファイルを載せる。拒否される経路も含む。

![接続構成マップ](../docs/images/14-connectivity-map.ja.drawio.svg)

## 図の更新

図は [tools/gen_diagrams.py](../tools/gen_diagrams.py) が生成する。編集可能な draw.io 図を SVG に埋め込んでいるため、GitHub ではそのまま表示され、draw.io（デスクトップ版や VS Code 拡張）でも開ける。

```sh
# draw.io の CLI（初回のみ）
brew install --cask drawio
# 英語・日本語の図を全件再生成
uv run python tools/gen_diagrams.py
# 一部だけ再生成
uv run python tools/gen_diagrams.py 02 04
# 1 言語だけ再生成（en または ja）
uv run python tools/gen_diagrams.py --lang ja
```

- 既定は英語。`docs/images/NN-*.drawio.svg` が英語版、`docs/images/NN-*.ja.drawio.svg` が日本語版で、`*.ja.md` は日本語版を参照する。ジェネレーターの文言はすべて `tr("English", "日本語")` で書いているため、両言語を同時に更新する。
- Terraform を変更したら、同じ変更でジェネレーターの該当図も更新する。生成し直すと draw.io での手修正は上書きされるため、残したい変更はジェネレーターに反映する。
- 13 と 14 はすべての Terraform ファイルにまたがる。`depends_on`、リソース間の参照、NSG 規則、Private Endpoint、ingress、ID、ロール割り当てを変えたら、同じ変更で更新する。
- 08〜12 は、`src/factory` をもとにジェネレーターの `Seq` ヘルパーで描いたユースケースごとの通信の流れのシーケンス図（[図の一覧](../docs/README.ja.md#図)）。アプリケーションのエンドポイント・ID・ステージの順序を変えたら、同じ変更で該当する流れ図も更新する。
- アイコンは Microsoft Azure Architecture Icons（[msicons.com](https://msicons.com/) から取得）。出典と利用条件は [docs/images/icons/README.md](../docs/images/icons/README.ja.md) に記載した。
