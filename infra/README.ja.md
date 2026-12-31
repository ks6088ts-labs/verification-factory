# infra — Terraform 構成とアーキテクチャ図

[English](./README.md) | 日本語

`azd provision` で適用する Terraform（azurerm／azapi／azuread）の構成と、対応するアーキテクチャ図をまとめています。この Terraform は、Azure Japan East の 1 つのリソースグループに、架空の 2 銀行のスタンプ、連合コントロールプレーン、閉域ネットワーク、AI、監視、評価 Job を作成します。扱うのは合成データだけで、本番決済への経路は作成しません。デプロイの手順は [DEPLOY.ja.md](./DEPLOY.ja.md) を参照してください。

![全体概要](../docs/images/01-overview.ja.drawio.svg)

Terraform の全ファイルにまたがる図が 2 つあります。[13 リソースの依存関係](../docs/images/13-resource-dependencies.ja.drawio.svg)は、azd と Terraform がリソースを作成する順序とその理由を示します。[14 接続構成マップ](../docs/images/14-connectivity-map.ja.drawio.svg)には、すべての接続について経路、プロトコル、ID、ロールを載せています。詳しくは[依存関係と接続構成](#依存関係と接続構成)で説明します。

## ファイルと図の対応

| ファイル | 主なリソース | 図 |
| --- | --- | --- |
| [main.tf](./main.tf) | リソースグループ、Log Analytics、App Insights、ACR、VNet（snet-cae／snet-pe）、NSG、Private DNS ゾーン 7 個、Container Apps 環境、Azure Policy（許可リージョンの指定、Global モデルデプロイの拒否。`in-country` では Data Zone も拒否） | [01](../docs/images/01-overview.ja.drawio.svg)・[04](../docs/images/04-network-security.ja.drawio.svg) |
| [modules/bank_stamp/main.tf](./modules/bank_stamp/main.tf) | 銀行ごとの SQL、Storage（Blob とキュー `runs`）、Key Vault と署名鍵、Private Endpoint、ポータル、オラクル、ワーカー Job、Easy Auth、RBAC、診断設定 | [02](../docs/images/02-bank-stamp.ja.drawio.svg) |
| [federation.tf](./federation.tf) | `module "bank"`（`for_each = var.banks`）、連合の SQL とポータル、監視エンジン、Easy Auth、リダイレクト URI | [03](../docs/images/03-federation.ja.drawio.svg) |
| [identity.tf](./identity.tf) | UAMI（銀行の app／oracle、オプトインの銀行 worker、fed、eval）、オプトインの SQL 管理者グループ、AcrPull と Metrics Publisher、Entra アプリ登録、アプリロールとその割り当て | [05](../docs/images/05-identity-access.ja.drawio.svg) |
| [ai.tf](./ai.tf) | AI Services（Data Zone Standard の gpt-6.3-astra、Regional Standard の gpt-4.1-mini／gpt-4o）、Private Endpoint、OpenAI User ロール | [01](../docs/images/01-overview.ja.drawio.svg)・[04](../docs/images/04-network-security.ja.drawio.svg) |
| [ai_gateway.tf](./ai_gateway.tf) | オプトインのみ：APIM StandardV2 の AI ゲートウェイ（委任サブネット、Gateway のプライベートエンドポイント、Entra トークンの検証、トークンの上限とメトリクス）と Defender for AI のプラン | [01](../docs/images/01-overview.ja.drawio.svg)・[04](../docs/images/04-network-security.ja.drawio.svg)（破線） |
| [agents.tf](./agents.tf) | オプトインのみ：銀行ごとの Foundry プロジェクト（ホステッド A1・A2・A5）、エージェント用サブネットとネットワーク注入、銀行ごとのサンドボックスグループ、RBAC、Prompt Shields の RAI ポリシー | [01](../docs/images/01-overview.ja.drawio.svg)（破線。サンドボックスは図になく、下記で説明） |
| [hosted-agents/azure.yaml](./hosted-agents/azure.yaml) | オプトインのみ：3 つのホステッドエージェントを `azd ai agent` でデプロイする、銀行ごとの azd テンプレート | — |
| [tests/opt_in.tftest.hcl](./tests/opt_in.tftest.hcl) | モック provider を使う `terraform test`：オプトインのリソースが既定では 1 つも作られないことと、全オプションを同時に有効にしても plan できることの確認 | — |
| [monitoring.tf](./monitoring.tf) | Action Group、ログアラート 6 種（cutover-hold／security-denied と、サービスレベルの api-slow／api-errors／work-stopped／monitor-silent）、Workbook、予算 | [06](../docs/images/06-observability-ops.ja.drawio.svg) |
| [ops.tf](./ops.tf) | ops Storage（`eval-results`）、評価 Job、運用 Job（probe-a／restore-a と、一時的な SQL データベースで監視を再生する monbench）、GitHub OIDC 用の UAMI とフェデレーション資格情報 | [06](../docs/images/06-observability-ops.ja.drawio.svg)・[07](../docs/images/07-cicd-deploy.ja.drawio.svg) |
| [variables.tf](./variables.tf)・[outputs.tf](./outputs.tf)・[main.tfvars.json](./main.tfvars.json) | 入力（銀行、モデル、予算、OPERATOR_IP など）と、azd に渡す出力 | — |
| [DEPLOY.ja.md](./DEPLOY.ja.md) | デプロイの手順：設定、ローカルまたはリモートの Terraform state、削除、トラブルシューティング | — |
| [provider.conf.json](./provider.conf.json) | オプトインのリモート Terraform state で使うバックエンド設定のテンプレート（[DEPLOY.ja.md の 4 節](./DEPLOY.ja.md#4-リモートの-terraform-state-でデプロイする)） | — |
| [default_tags.json](./default_tags.json) | デプロイするすべての Azure リソースに付ける既定のタグ（下記） | — |

## 既定のタグ

この構成でデプロイするすべての Azure リソースに付けるタグ（`owner`、`SecurityControl`、`CostControl`）は、[default_tags.json](./default_tags.json) だけで定義しています。このファイルを編集すれば全リソースの値をまとめて変更できるので、`.tf` ファイルやスクリプトに同じ値を書かないでください。

- Terraform は [main.tf](./main.tf) でこのファイルを `local.default_tags` に読み込み、シナリオ固有のタグ（`azd-env-name`、`workload`、`data`）を重ねて `local.tags` を作ります。タグを付けられるリソースにはすべて `tags = local.tags` か `merge(local.tags, …)` を指定し、銀行スタンプには `var.tags` として渡します。既存のリソースのタグは、次回の `azd provision` で更新されます。
- [tfstate.sh](../scripts/azd/tfstate.sh) の `bootstrap` は、リモート state 用のリソースグループとストレージアカウントを作成するときに、同じタグを付けます。既存のものがある場合は、ほかのタグを残したまま追加します。スクリプトは 1 行につき 1 組の `"key": "value"` を読み取るため、ファイルは入れ子のない形にし、値には文字列だけを使ってください。
- 次のものにはタグを付けません。ARM の `tags` プロパティがないリソース種別（ロール割り当て、サブネット、診断設定、Container Apps の認証設定、APIM の API とロガー、モデルデプロイ、予算、ポリシー定義と割り当て、Defender の価格設定）、Entra ID のオブジェクト、Key Vault のキーです。キーについては、作成要求を送っても既存のキーが更新されず、タグを付けると plan のたびに差分として表示されてしまいます。
- [test_infra_tags.py](../tests/test_infra_tags.py) は、新しいリソースに `tags` がなく、タグを付けられない種別の一覧にも載っていない場合に失敗します。タグの指定が `local.tags` から始まっていない場合も同様です。

## デプロイ

デプロイの手順は [DEPLOY.ja.md](./DEPLOY.ja.md) にまとめてあり、実行には [deploy.sh](../scripts/azd/deploy.sh) を使います。前提条件と[すべての設定](./DEPLOY.ja.md#2-デプロイの設定入力を-1-か所に集約)に加えて、[ローカル](./DEPLOY.ja.md#3-ローカルの-terraform-state-でデプロイする)の state を使う方法と、オプトインで Azure Blob Storage の[リモート Terraform state](./DEPLOY.ja.md#4-リモートの-terraform-state-でデプロイする) を使う方法を説明しています。[デモ用の単独利用者の免除](./DEPLOY.ja.md#24-デモ用の単独利用者の免除デモ専用)、環境の削除、["already exists" エラーの切り分け](./DEPLOY.ja.md#71-azd-provision-で-already-exists-と表示される場合)についても、同じガイドを参照してください。

## モデルの処理場所

モデルが要求を処理する場所は、azd 環境の `MODEL_PROCESSING` で決めます。判断の理由は [ADR-I03](../docs/adr/ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.ja.md#決定) を参照してください。

| 値 | デプロイの種別 | 既定モデル | 用途 |
| --- | --- | --- | --- |
| `""` または `apac-datazone` | Data Zone Standard と Regional Standard | `gpt-6.3-astra` | 合成データ専用。要求は APAC データゾーン内のどこでも処理される可能性があるため、HG-RES は満たさない |
| `in-country` | Regional Standard のみ。Data Zone はポリシーで拒否する | `gpt-4.1-mini` | 処理をリージョンの属する Azure geography 内に留める |

- どちらの値でも、Global のデプロイはポリシーで拒否します。
- [default_tags.json](./default_tags.json) の `data` タグの値は、ワーカーにも渡します。値が `synthetic-only` でない場合、データゾーンを使うモードの実行はすべて `BlockedConfiguration` で停止します。
- 既存の環境で値を変えると、次のプロビジョニングでモデルのデプロイが追加または削除されます。
- Data Zone を使う既定の構成は `terraform test`（プロバイダーはモック）で確認しました。デプロイの記録はまだありません。利用には Data Zone Standard のクォータが必要で、既定では毎分 200,000 トークンです。

## ガバナンスの追加機能（オプトイン）

ガバナンスの追加機能は 3 つあり、azd 環境で設定しない限り無効です。いずれも既存の統制を強めるだけで、権限を新たに与えることはありません。採用した理由は ADR-I07 と ADR-A03 に記載しています。

| azd 環境変数 | 値 | 効果 |
| --- | --- | --- |
| `FACTORY_RUNTIME_POLICY` | `""`（無効）、`default` | エージェントが同梱の実行時ポリシーに従い、モデルとツールの境界で拒否、エスカレーション、マスキング、警告を行う。ポリシーが不正な場合は、事前検査で実行を止める |
| `AI_GATEWAY` | `""`（無効）、`apim`、続いて `apim-private` | APIM StandardV2 のゲートウェイを作成し、`AOAI_ENDPOINT` の向き先をゲートウェイに変える。APIM の公開アクセスを無効にできるのはプライベートエンドポイントの作成後なので、まず `apim` で、次に `apim-private` でもう一度プロビジョニングする |
| `DEFENDER_FOR_AI` | `""`（無効）、`on` | Defender for AI の脅威保護を有効にする。**サブスクリプション全体に適用されるプランで、`azd down` を実行するとサブスクリプション全体が Free に戻る。** 専用のサブスクリプションでのみ使用する |

値は[デプロイ設定ファイル](./DEPLOY.ja.md#21-設定ファイル)で設定します。`AI_GATEWAY` の 2 回目のプロビジョニングについては、[DEPLOY.ja.md の 5.3 節](./DEPLOY.ja.md#53-オプトイン機能の追加手順)を参照してください。

- 動作は `terraform validate`／tflint とローカルテストでしか確認していません。このリポジトリではデプロイも測定も行っておらず、APIM StandardV2 の費用は予算の数字に含まれていません。
- ゲートウェイは、プラットフォームのマネージド ID が取得した Entra トークンだけで呼び出し元を認証し、モデルは自身のマネージド ID で呼び出します。要求と応答の本文はログに記録しません。また、ゲートウェイでは Content Safety を構成していません。
- ゲートウェイを通るのはモデルとの通信だけで、ツールの呼び出しは対象になりません。ツールの呼び出しは、charter と実行時ポリシーで統制します。
- 実行時ポリシーによる拒否とエスカレーションの判断（`policy.decision` イベント）は、[monitoring.tf](./monitoring.tf) にある既存のログアラート `security-denied` の対象になります。

## エージェント実行基盤の選択肢（オプトイン）

エージェントを動かす場所と、動作に使う ID を変更できます。ただし、判断の主体は変わりません。どの選択肢でも、すべての下書きの再検証、状態の保持、証拠への署名は、引き続きワーカーが行います。azd 環境で設定しない限り無効です。採用した理由は、ADR-I08、ADR-I09、[脅威モデル](../docs/threat-model.ja.md)を参照してください。

| azd 環境変数 | 値 | 効果 |
| --- | --- | --- |
| `WORKER_IDENTITY` | `""`（無効）、`split` | 各銀行のワーカーに専用のマネージド ID を割り当て、キューの処理、証拠への署名、オラクルの呼び出しに使う。キューへの投入、レシートへの署名、ジョブの起動は、引き続きポータルが行う。どちらも SQL を使うため、SQL の Entra 管理者は 2 つの ID を含むセキュリティグループになる。デプロイ担当者には、Entra セキュリティグループを作成できる権限が必要。鍵単位の署名権限はどちらのモードにも適用される |
| `AGENT_HOST` | `""`（無効）、`foundry-hosted` | AI アカウントのプロジェクト管理を有効にし、銀行ごとに `proj-<bank>` を作成する。エージェントの送信通信はネットワーク注入によって `snet-agents`（インターネットを拒否する同じ NSG を適用）を経由させ、ワーカーには自行のプロジェクトに限って `Azure AI User` を付与する。以後、ワーカーはホステッド A1・A2・A5 を呼び出す |
| `HOSTED_AGENT_PRINCIPALS` | `<bank>:<a1\|a2\|a5>:<client_id>:<principal_id>;…` | エージェントのデプロイ後に設定する。各エージェントにモデルへのアクセスを、その銀行の A2 だけにオラクルへのアクセスを許可し、人ではないプリンシパルとして登録する |
| `DRILL_HOST` | `""`（無効）、`aca-sandbox` | 環境にリンクしたサンドボックスグループ（プレビュー）を銀行ごとに作成し、その銀行のワーカーだけに `Container Apps SandboxGroup Data Owner` を付与する |
| `SANDBOX_DISK_IMAGE` | ディスクイメージ ID | デプロイ後に、固定したアプリイメージのダイジェストから作成する、サンドボックス用のディスクイメージを指定する。指定がない場合は、事前検査で実行を止める |
| `MODEL_GUARDRAILS` | `""`（無効）、`prompt-shields` | すべてのモデルデプロイに、遮断型の RAI ポリシー（ジェイルブレイク、間接攻撃、有害カテゴリ）を適用する |

値は[デプロイ設定ファイル](./DEPLOY.ja.md#21-設定ファイル)で設定します。ホステッドエージェントのデプロイ（[hosted-agents](./hosted-agents/azure.yaml) を使い、銀行ごとに 1 つの azd 環境を作成）、`HOSTED_AGENT_PRINCIPALS` の設定、サンドボックスのディスクイメージの作成は、[DEPLOY.ja.md の 5.3 節](./DEPLOY.ja.md#53-オプトイン機能の追加手順)に示す追加手順で行います。

- 動作は `terraform validate`、tflint、`terraform test`（モック provider）でしか確認していません。このリポジトリではデプロイも測定も行っておらず、費用は予算の数字に含まれていません。
- **Azure で使う前に対処が必要な、既知の不足：**
  - ワーカーは、リージョンごとのサンドボックスのデータプレーン（`management.<region>.azuredevcompute.io`）に接続する必要がありますが、NSG のサービスタグによる許可リストではこの通信が許可されていません。
  - ホステッド A2 は、`snet-agents` から銀行の内部オラクルの名前を解決して接続できなければなりませんが、Container Apps の内部 DNS はここでは用意していません。接続できない場合でも、ワーカーはすべての計画を自行のオラクルで再実行します。
  - 既存の AI アカウントでネットワーク注入やプロジェクト管理を有効にすると、アカウントの置き換えが必要になる場合があります。
  - ホステッドエージェントのセッション状態とサンドボックスのデータプレーンについて、HG-RES に関わる所在は Unknown です。
- 鍵単位の署名（既定）への変更に伴い、次回のプロビジョニングで、Key Vault 全体を対象とする `Key Vault Crypto User` の割り当てが、鍵をスコープとする 2 つの割り当てに置き換わります。

## 図の見方

どの図も、色分けしたゾーン、番号付きの解説、凡例で構成しています。ゾーンの色は、GitHub＝灰、Entra・人＝紫、Bank-A＝青、Bank-B＝青緑、連合＝橙、共有基盤・ID＝緑、監視・評価＝黄、AI＝マゼンタ、ネットワーク＝灰青、ガードレール・禁止＝赤です。線の種類（処理の流れ、データ、レシート、認証、AI、テレメトリ、デプロイ、拒否）は、各図の凡例で確認できます。

### 02 銀行スタンプ（modules/bank_stamp）

![銀行スタンプの詳細](../docs/images/02-bank-stamp.ja.drawio.svg)

### 03 連合コントロールプレーン（federation.tf）

![連合コントロールプレーンの詳細](../docs/images/03-federation.ja.drawio.svg)

### 04 ネットワークとセキュリティ（main.tf・ai.tf）

![ネットワークとセキュリティ](../docs/images/04-network-security.ja.drawio.svg)

### 05 ID とアクセス（identity.tf）

![ID とアクセス](../docs/images/05-identity-access.ja.drawio.svg)

### 06 監視・評価・運用（monitoring.tf・ops.tf）

![監視・評価・運用](../docs/images/06-observability-ops.ja.drawio.svg)

### 07 CI/CD とデプロイ（GitHub Actions・azd・Terraform）

![CI/CD とデプロイ](../docs/images/07-cicd-deploy.ja.drawio.svg)

## 依存関係と接続構成

次の 2 つの図は、すべての Terraform ファイルと azd のフックを対象としています。コードをもとに描いた設計図であり、デプロイしたことの証拠ではありません。

### 13 リソースの依存関係（azd のフックとすべての .tf）

列は作成順に並んでいます。太い矢印は明示的な `depends_on` や待機、細い矢印はほかのリソースの値の参照、破線はオプトインの項目です。

番号付きの解説では、作成順の理由を説明しています。ポリシーはモデルデプロイより前、NSG は Container Apps 環境より前、DNS リンクと AcrPull はアプリより前に作成し、AI の Private Endpoint は最後に作成します。このほか、module.bank と連合の間で依存関係の循環を避ける方法、オプトイン機能のための 2 回目のプロビジョニング、名前の再利用についても触れています。

![リソースの依存関係と作成順](../docs/images/13-resource-dependencies.ja.drawio.svg)

### 14 接続構成マップ（すべての .tf）

接続元と接続先の関係を、外部 ingress、内部 ingress、Private Endpoint とその Private DNS ゾーン、NSG のサービスタグという経路ごとに示した図です。描いているのは Bank-A ですが、Bank-B も同じ構成です。番号付きの接続表には、各接続のプロトコルとポート、経路、ID、認可（RBAC またはアプリロール）、定義しているファイルを、拒否される経路も含めて載せています。

![接続構成マップ](../docs/images/14-connectivity-map.ja.drawio.svg)

## 図の更新

図は [tools/gen_diagrams.py](../tools/gen_diagrams.py) で生成します。SVG の中に編集可能な draw.io の図を埋め込んでいるため、GitHub でそのまま表示できるだけでなく、draw.io（デスクトップ版や VS Code 拡張機能）でも開けます。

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

- 既定の言語は英語です。`docs/images/NN-*.drawio.svg` が英語版、`docs/images/NN-*.ja.drawio.svg` が日本語版で、`*.ja.md` からは日本語版を参照します。ジェネレーター内の文言はすべて `tr("English", "日本語")` の形で書いているので、両言語を同時に更新してください。
- Terraform を変更するときは、ジェネレーターの該当する図も同じ変更の中で更新します。再生成すると draw.io で加えた手修正は上書きされるため、残したい変更はジェネレーターに反映してください。
- 図 13 と 14 は、すべての Terraform ファイルに関係します。`depends_on`、リソース間の参照、NSG 規則、Private Endpoint、ingress、ID、ロール割り当てのいずれかを変えたときは、同じ変更の中で両方の図も更新してください。
- 図 08〜12 は、ユースケースごとの通信の流れを表すシーケンス図です。`src/factory` をもとに、ジェネレーターの `Seq` ヘルパーで描いています（[図の一覧](../docs/README.ja.md#図)）。アプリケーションのエンドポイント、ID、ステージの順序を変えたときは、該当する図も同じ変更の中で更新してください。
- アイコンには Microsoft Azure Architecture Icons（[msicons.com](https://msicons.com/) から取得）を使っています。出典と利用条件は [docs/images/icons/README.md](../docs/images/icons/README.ja.md) に記載しています。
