# Azure へのデプロイ（azd＋Terraform）

[English](./DEPLOY.md) | 日本語

このリポジトリのデプロイ手順を 1 か所にまとめたガイド。1 つのスクリプト [deploy.sh](../scripts/azd/deploy.sh) がデプロイ全体を行う。azd 環境を作成し、設定を反映し、選んだ場合はリモートの Terraform state を準備し、`azd up` を実行して結果を確認する。同じスクリプトで環境の削除もできる。このガイドは、前提条件、すべての設定、ローカル state とリモート state の手順、デプロイ後の手順、削除、トラブルシューティングを扱う。構成と Terraform のファイルは [infra/README.ja.md](./README.ja.md) に、デプロイがリソースを作る順序は[図 13](../docs/images/13-resource-dependencies.ja.drawio.svg) に、作られる接続の一覧は[図 14](../docs/images/14-connectivity-map.ja.drawio.svg) に、デプロイ後の検証と証拠の収集は[検証計画の 11 章](../docs/validation.ja.md#11-azureの配置から証拠を集める)にある。

**1 つの日付からすべての名前を決める。** デプロイごとに `DEPLOY_DATE`（`YYMMDD` 形式の日付）を 1 回だけ設定する。スクリプトはそこから環境名 `cap6-YYMMDD` と、リモート state の場合は専用の状態用アカウントの名前を導出する（[2.2 節](#22-生成される名前とスクリプトの入力)）。このため、同じシェルでの各コマンド（計画、デプロイ、失敗後の再実行、削除）は同じ環境を対象にし、別の日のデプロイが以前の環境のリソースと衝突することもない（[7.1 節](#71-azd-provision-の-already-exists)）。

これは手順であり、ここで実施したデプロイの証拠ではない。ローカル試験、[スクリプトのスタブ試験](../tests/test_deploy.py)、`terraform test` は、デプロイが成功することを示すものではない。

**Copilot SDK ハーネスへの移行：** [会社 profile と Agent／Skill 定義](../docs/agent-harness.ja.md)を image に同梱し、対応 runtime はサービス起動時ではなく image build 時に取得・検証する。旧 Agent 調整設定 `AOAI_DEPLOYMENT`、`BUDGET_MAX_*`、`LLM_TIMEOUT_S`／`LLM_MAX_RETRIES` を廃止して profile を使う。Endpoint、承認済み deployment、managed identity は配備設定に残す。`factory.hosted/v2` に対応する worker とオプトイン hosted image は同時に更新する。信頼できる snapshot のない旧未完了 run には新規 run が必要である。新しい Azure サービスは不要で、この移行の実配置はここでは行っていない。

## どの手順を使うか

| | [ローカル state（3 節）](#3-ローカルの-terraform-state-でデプロイする) | [リモート state（4 節）](#4-リモートの-terraform-state-でデプロイする) |
| --- | --- | --- |
| コマンド | `./scripts/azd/deploy.sh local` | `./scripts/azd/deploy.sh remote` |
| Terraform の状態 | この端末の `.azure/<env>/infra/terraform.tfstate`（git 管理外） | Azure Storage アカウント内の Blob（azurerm バックエンド。Blob のリースでロック） |
| 後で `azd provision`／`azd down` を実行できる人 | この端末だけ | 状態用アカウントの `Storage Blob Data Contributor` と同じ `TFSTATE_*` の値を持つ運用担当者 |
| 追加の Azure リソース | なし | 状態用アカウント（既定ではサブスクリプションで共有、または環境専用） |
| 主な用途 | 短期間のデモや試用の環境 | 複数の運用担当者で共有する環境、長期間維持する環境 |

どちらも同じ[設定](#2-デプロイ設定すべての入力を-1-か所に)を使う。CI（`terraform init -backend=false`）と `deploy.yml`（`azd deploy` のみ）は、どちらを選んでも影響を受けない。キットのリリース鍵（`.azure/<env>/kit-publisher.pem`）は、どちらの方式でもデプロイした端末に残る。

## 1. 前提条件（端末とテナントごとに 1 回）

- ツール：Azure CLI、azd、Terraform、uv、OpenSSL、curl。macOS では、フックが `sha256sum` と `base64 -w0` を使うため GNU coreutils（`brew install coreutils`）も必要。`deploy.sh` は Homebrew の coreutils を自分で `PATH` に追加し、ツールが足りなければメッセージを表示して停止する。
- Azure：サブスクリプションでリソース、Azure RBAC のロール割り当て、ポリシー定義を作成できる権限。**所有者**、または**共同作成者**と**ユーザー アクセス管理者**の両方。共同作成者だけではロール割り当てもポリシーも作成できず、ロールベースのアクセス制御管理者ではポリシーを作成できない。
- Entra ID：アプリ登録を作成し、管理者の同意を与えられる権限。**クラウドアプリケーション管理者**（またはグローバル管理者）。
- どちらのロールも、デプロイと削除のたびに有効になっている必要がある。Privileged Identity Management（PIM）での一時的な有効化でよい（[1.1](#11-pim-でロールを有効化する)）。
- `WORKER_IDENTITY=split` では、Entra のセキュリティグループを作成できる権限も必要。
- 人：統制されたデプロイには **2 人の人間のアカウント**が必要（ウェーブを承認するには 3 人。CAB の定足数は別人 2 名）。加えて、申請者とは別人の[レガシー専門家](#legacyexpert-ロール)が必要。アカウントが 1 つしかないデモでは[デモ用の単独利用者の免除](#24-デモ用の単独利用者の免除デモ専用)を使える。これは統制された構成ではない。

### 1.1 PIM でロールを有効化する

常時割り当てられているロールについては、この節は不要。ロールが「資格がある」だけの場合は、サインインの前に有効化する。Azure のロールと Entra のロールは別の一覧にあるため、それぞれ有効化する。

1. [Microsoft Entra 管理センター](https://entra.microsoft.com)→「ID ガバナンス」→「Privileged Identity Management」→「自分のロール」を開く。
2. **「Microsoft Entra ロール」**で、クラウドアプリケーション管理者を有効化する（[Microsoft の手順](https://learn.microsoft.com/ja-jp/entra/id-governance/privileged-identity-management/pim-how-to-activate-role)）。
3. **「Azure リソース」**で、デプロイ先のサブスクリプションの所有者（または共同作成者とユーザー アクセス管理者の両方）を有効化する（[Microsoft の手順](https://learn.microsoft.com/ja-jp/entra/id-governance/privileged-identity-management/pim-resource-roles-activate-your-roles)）。
4. 有効化の期間は、デプロイとその後の[管理者の同意](#51-ブラウザーでのサインインに必要な管理者の同意環境ごとに-1-回)が終わるまでの長さにする。組織で承認が必要な場合は、各ロールが有効と表示されるまで待つ。
5. 有効化した**後に**サインインする（[1.2](#12-サインインする)）。Azure CLI が既にサインイン済みなら、先に `az logout` を実行する。有効化より前に発行されたトークンには、ロールが反映されていないことや、`401` で拒否されることがある（[7.2](#72-その他の既知のエラー)）。

デプロイと同意が終わったら、「自分のロール」で両方のロールを非アクティブ化する。再デプロイや[削除](#6-削除)の前には、もう一度有効化する。

### 1.2 サインインする

リポジトリ直下で、端末ごとに 1 回サインインする（トークンの期限が切れたときと、ロールを有効化した後は再実行する）。

```bash
az login
az account show --query "{subscription:name, id:id, user:user.name}" -o table
azd config set auth.useAzCliAuth true
uv sync --frozen
```

テナントは `az login --tenant <tenant-id>`、デプロイ先のサブスクリプションは `az account set --subscription <subscription-id>` で選ぶ。`auth.useAzCliAuth` は Azure CLI のサインインを使う azd のグローバル設定で、`azd auth login` でもよい。どちらかの CLI がサインインしていなければ、スクリプトは停止する。

このガイドの後半にある手動のコマンドブロックには `#` コメントを含むものがある。zsh に貼り付ける前に `setopt interactivecomments` を実行する。`deploy.sh` を実行するコマンドには何も必要ない。

## 2. デプロイ設定（すべての入力を 1 か所に）

デプロイへの入力はすべて、最終的に環境の azd 環境の値（`.azure/<env>/.env`）になる。[main.tfvars.json](./main.tfvars.json) がこれを Terraform に渡し、[azure.yaml](../azure.yaml) のフックがこれを読む。値を設定するのは `deploy.sh` だけで、設定は環境変数または 1 つの設定ファイルで渡す。azd 環境の値ではない Terraform 変数（たとえば `budget_amount`、`banks`、`models`、`egress_lockdown`）は [variables.tf](./variables.tf) の既定値のままになる。

### 2.1 設定ファイル

設定を何も渡さなければ、`deploy.sh` はすべての任意機能を無効にした 1 アカウントのデモ（`DEMO_SINGLE_USER=on`）をデプロイする。何かを変えるには、設定を 1 つのファイルに書き、`--settings` で渡す。このファイルはすべての設定を既定値付きで列挙する。`.azure/` は git 管理外なので、ファイルはローカルに残る。作成した後で値を編集する。

```bash
cat > .azure/deploy.env <<'EOF'
# 人と職務分離
# "on" = 1 つのアカウントが人間のロールをすべて持つ（デモ専用、職務分離を免除）。"" = 統制あり
DEMO_SINGLE_USER=on
# 1 人目：申請者・運用者・PMO。空ならサインイン中の利用者
REQUESTER_UPN=
# 2 人目（統制あり：必須、別人）：CAB・行内監査・SimPermit 発行
APPROVER_UPN=
# 3 人目（統制あり：任意、別人）：2 人目の CAB。ウェーブの承認に必要
CAB_MEMBER_UPN=
# レガシー専門家（統制あり：1 人目と別人。空なら全 run が A1 後に停止）：全銀行で A1 カタログを確認する
LEGACY_EXPERT_UPN=
# ネットワーク
# 空 = プライベートエンドポイントのみ。またはデータプレーンのファイアウォールに許可する自分の IPv4
OPERATOR_IP=
# ガバナンスの追加機能：締める方向だけ。空で無効
# "" | default
FACTORY_RUNTIME_POLICY=
# "" | apim（1 回目のプロビジョニング）、次に apim-private（5.3 節）
AI_GATEWAY=
# "" | on  -- サブスクリプション全体のプラン。azd down でサブスクリプション全体が Free に戻る
DEFENDER_FOR_AI=
# "" | prompt-shields
MODEL_GUARDRAILS=
# エージェント実行基盤の選択肢：空で無効
# "" | split  -- Entra のセキュリティグループを作成できる権限が必要
WORKER_IDENTITY=
# "" | foundry-hosted  -- ホステッドエージェントは後で配置する（5.3 節）
AGENT_HOST=
# "" | aca-sandbox  -- 実行には配置後に設定する SANDBOX_DISK_IMAGE が必要（5.3 節）
DRILL_HOST=
# リモート state のみ（deploy.sh remote）
# "" = サブスクリプションで共有する状態用アカウント | on = この環境専用のアカウント
TFSTATE_DEDICATED=
EOF
```

たとえば統制されたデプロイでは、`DEMO_SINGLE_USER=` にし、`APPROVER_UPN`、`CAB_MEMBER_UPN`、`LEGACY_EXPERT_UPN` を記入する。ファイルを使わない場合は、`AI_GATEWAY=apim ./scripts/azd/deploy.sh local` のように設定を環境変数でも渡せる。ファイルを渡した場合、ファイルに書かれた名前はファイルの値が優先される。

スクリプトによる設定の反映:

- **新しい**環境にはすべての設定を反映する。渡された値、なければ上の既定値を使う。
- **既存の**環境（再実行や後からの変更）には、ファイルまたはコマンドラインで渡された設定だけを反映し、他の値はそのまま残す。ファイルが環境の設定の唯一の出所であり続けるよう、毎回同じファイルを渡す。
- 規則は `preprovision` フックが適用する。免除がなければ同一の UPN と、`REQUESTER_UPN` と同じ `LEGACY_EXPERT_UPN` を拒否する。`APPROVER_UPN`、`CAB_MEMBER_UPN`、`LEGACY_EXPERT_UPN` が空の場合は警告するだけなので、そのデプロイには値を設定して再度デプロイするまで承認者がいない（専門家が空なら、A1 を越える run もない）。

#### LegacyExpert ロール

アプリは baseline を含むすべての新規 run を A1 後に停止し、人の `Bank.<bank>.LegacyExpert` がカタログの固定 digest／状態版を確認するまで進めない。[identity.tf](./identity.tf) はこの **User-only** アプリロールを定義し、全銀行で `LEGACY_EXPERT_UPN` にだけ割り当てる。免除がなければ専門家は申請者と別人でなければならない（`preprovision`、Terraform の変数検証、および自分の run のレビューを `SelfApproval` として拒否するアプリの 3 か所で確認する）。この設定は別途承認された人の専門家にだけ使う。managed identity／agent に付与せず、Operator／Auditor から暗黙に推定せず、関門を迂回しない。`DEMO_SINGLE_USER=on` では、`preprovision` が空の値を申請者で補い、アプリはそのレビューを `SoDWaivedDemo` として監査する。これは独立した専門家のレビューではない。

専門家は理由／訂正付き `Approved`／`Returned` を記録する。専門家や MCP bridge ではなく運用者が、別人発行の有効 SimPermit で再開する。出典／profile 変更は新規 run を要する。ローカルでは架空利用者 `expert` で人の役割を試す。2026-12-12 にデモの免除を有効にした参照環境へこの関門を配置し、サインイン中の利用者がロールを持った状態で、`cloud_e2e.py` が全 run の `CatalogReviewRequired` での停止、レビュー（HTTP 201）、再開を観測した。別人で独立に承認された専門家によるレビューは未実施である。2026-12-12 より前の Azure 撮影はこの関門より前のものである。

### 2.2 生成される名前とスクリプトの入力

日付の値は `DEPLOY_DATE` だけである。設定されていなければ、スクリプトが `date +%y%m%d` を 1 回読む。同じシェルの後続のコマンドや、日付が変わった後の再実行で再利用できるよう、自分で export しておく。

1 つの日付が 1 つの環境になる。同じ端末で同じ日付で実行すると、別の環境を作らずにその環境の続きになる。同じ日に 2 つ目の環境を作る場合や、複数の人が同じ日に 1 つのサブスクリプションへデプロイする場合は、`ENV_NAME` も設定する（例：`ENV_NAME=cap6-261108b`。15 文字以内）。

| 名前 | 導出元 | 例（`DEPLOY_DATE=261108`） |
| --- | --- | --- |
| azd 環境 `ENV_NAME` | `cap6-` ＋ `DEPLOY_DATE` | `cap6-261108`（リソースグループ `rg-cap6-261108`） |
| state の Blob `TFSTATE_KEY`（リモート） | `ama-capstone.<ENV_NAME>.tfstate` | `ama-capstone.cap6-261108.tfstate` |
| 専用の状態用アカウント（リモート、`TFSTATE_DEDICATED=on`） | `sttfstate` ＋ `DEPLOY_DATE` ＋ `<サブスクリプション>/<ENV_NAME>` の SHA-256 の 16 進 8 文字（アカウント名は世界で一意なため） | `sttfstate261108` ＋ 16 進 8 文字 |
| そのリソースグループ | `rg-tfstate-<ENV_NAME>` | `rg-tfstate-cap6-261108` |

その他のスクリプトの入力（すべて任意）:

| 入力 | 既定値 | 用途 |
| --- | --- | --- |
| `ENV_NAME` | `DEPLOY_DATE` から導出 | 名前で環境を指定する（たとえば以前に作った環境）。英小文字・数字・単独のハイフンの 2〜15 文字で、英字で始める。`ca-<env>-bank-a-portal` の上限が 32 文字のため |
| `AZURE_LOCATION` | `japaneast` | 新しい環境のリージョン |
| `AZURE_SUBSCRIPTION_ID` | Azure CLI のサブスクリプション | 新しい環境のサブスクリプション。既存の環境は Azure CLI のサブスクリプションと一致している必要がある |
| `TFSTATE_KEY` | `ama-capstone.<ENV_NAME>.tfstate` | state の Blob 名。最初のリモートでのデプロイより前だけ |
| `--preview` | 無効 | 計画だけ。`preprovision` フックと `azd provision --preview` を実行して停止する |
| `--settings FILE` | なし | [2.1](#21-設定ファイル) の設定を読む |

### 2.3 一覧：すべての azd 環境の値

| azd 環境の値 | 設定する者 | 値（既定値） | 効果 | 詳細 |
| --- | --- | --- | --- | --- |
| `REQUESTER_UPN` | 自分（[2.1](#21-設定ファイル)）。空なら `preprovision` がサインイン中の利用者で補う | UPN | 1 人目：銀行の運用者、連合の PMO（申請者） | [2.4](#24-デモ用の単独利用者の免除デモ専用) |
| `APPROVER_UPN` | 自分 | UPN（`""` なら警告） | 2 人目：CAB メンバー、行内監査、SimPermit を発行するレジリエンス担当。免除がなければ申請者と別人にする | [2.4](#24-デモ用の単独利用者の免除デモ専用) |
| `CAB_MEMBER_UPN` | 自分 | UPN（`""` なら警告） | 3 人目：2 人目の CAB メンバー。ウェーブの承認には別人 2 名の CAB が必要 | [2.4](#24-デモ用の単独利用者の免除デモ専用) |
| `LEGACY_EXPERT_UPN` | 自分。免除時は空なら `preprovision` が申請者を補う | UPN（`""` なら警告） | レガシー専門家：全銀行の `Bank.<bank>.LegacyExpert`。各 run の A1 カタログを A2 の前に確認する。免除がなければ申請者と別人にする。空なら全 run が `CatalogReviewRequired` で止まる | [LegacyExpert ロール](#legacyexpert-ロール) |
| `DEMO_SINGLE_USER` | 自分 | `""`、`on`（`deploy.sh` の既定は `on`） | デモ専用の、人と人の職務分離の免除。統制を緩める | [2.4](#24-デモ用の単独利用者の免除デモ専用) |
| `OPERATOR_IP` | 自分。`preprovision` が `""` を設定 | `""` または IPv4 | データプレーンのファイアウォールに許可するデプロイ担当者の IPv4。`""` = プライベートエンドポイントのみ（組織ポリシーでいずれにせよ強制される場合がある）。状態用アカウントには適用しない | — |
| `FACTORY_RUNTIME_POLICY` | 自分 | `""`、`default` | エージェントが同梱の実行時ポリシーを強制する | [ガバナンスの追加機能](./README.ja.md#ガバナンスの追加機能オプトイン) |
| `AI_GATEWAY` | 自分 | `""`、`apim`、続いて `apim-private` | モデルのエンドポイントの前段に置く APIM StandardV2 ゲートウェイ | [ガバナンスの追加機能](./README.ja.md#ガバナンスの追加機能オプトイン)、[5.3](#53-オプトイン機能の追加手順) |
| `DEFENDER_FOR_AI` | 自分 | `""`、`on` | **サブスクリプション全体**の Defender for AI プラン。`azd down` でサブスクリプション全体が Free に戻る | [ガバナンスの追加機能](./README.ja.md#ガバナンスの追加機能オプトイン) |
| `MODEL_GUARDRAILS` | 自分 | `""`、`prompt-shields` | すべてのモデルデプロイに遮断型の RAI ポリシー | [エージェント実行基盤の選択肢](./README.ja.md#エージェント実行基盤の選択肢オプトイン) |
| `WORKER_IDENTITY` | 自分 | `""`、`split` | 銀行ごとのワーカーに別のマネージド ID | [エージェント実行基盤の選択肢](./README.ja.md#エージェント実行基盤の選択肢オプトイン) |
| `AGENT_HOST` | 自分 | `""`、`foundry-hosted` | 銀行ごとの Foundry プロジェクト。ワーカーはホステッド A1・A2・A5 を呼ぶ | [エージェント実行基盤の選択肢](./README.ja.md#エージェント実行基盤の選択肢オプトイン)、[5.3](#53-オプトイン機能の追加手順) |
| `HOSTED_AGENT_PRINCIPALS` | 自分。ホステッドエージェントの作成後 | `<bank>:<a1\|a2\|a5>:<client_id>:<principal_id>;…` | ホステッドエージェントへのモデルとオラクルのアクセス | [5.3](#53-オプトイン機能の追加手順) |
| `DRILL_HOST` | 自分 | `""`、`aca-sandbox` | 銀行ごとのサンドボックスグループ（プレビュー） | [エージェント実行基盤の選択肢](./README.ja.md#エージェント実行基盤の選択肢オプトイン)、[5.3](#53-オプトイン機能の追加手順) |
| `SANDBOX_DISK_IMAGE` | 自分。配置後 | ディスクイメージ ID | サンドボックスのディスクイメージ。ないと事前検査が実行を止める | [5.3](#53-オプトイン機能の追加手順) |
| `GITHUB_REPO` | `preprovision` が `git remote origin` から設定、または自分 | `owner/repo` | GitHub Actions OIDC の連携資格情報。`""` = なし | — |
| `TFSTATE_STORAGE_ACCOUNT` | `deploy.sh`（専用、[2.2](#22-生成される名前とスクリプトの入力)）または `bootstrap` | `sttfstate` ＋サブスクリプションから導いた 16 進 12 文字 | リモート state へのオプトインの切り替えと状態用アカウント | [4](#4-リモートの-terraform-state-でデプロイする) |
| `TFSTATE_RESOURCE_GROUP` | `deploy.sh`（専用）または `bootstrap` | `rg-tfstate-migration-resilience-factory` | 状態用アカウントのリソースグループ | [4](#4-リモートの-terraform-state-でデプロイする) |
| `TFSTATE_CONTAINER` | `bootstrap`／`sync` | `tfstate` | Terraform 状態のコンテナー | [4](#4-リモートの-terraform-state-でデプロイする) |
| `TFSTATE_KEY` | `deploy.sh`、または `bootstrap`／`sync` | `deploy.sh`：`ama-capstone.<ENV_NAME>.tfstate`。それ以外：`<AZURE_ENV_NAME>.tfstate` | この環境の状態の Blob 名。コンテナー内で一意にし、最初のリモートでのプロビジョニング後は変更しない | [4.5](#45-既存の状態用アカウントと-state-キー) |
| `TFSTATE_SUBSCRIPTION_ID` | `bootstrap`／`sync` | `AZURE_SUBSCRIPTION_ID` | 状態用アカウントのサブスクリプション | [4](#4-リモートの-terraform-state-でデプロイする) |
| `TFSTATE_LOCATION` | 自分（任意。デプロイ前に `azd env set` で設定） | `AZURE_LOCATION`（未設定なら `japaneast`） | リージョン。`bootstrap` がリソースを作るときだけ使う | [4](#4-リモートの-terraform-state-でデプロイする) |
| `AZURE_ENV_NAME`、`AZURE_LOCATION`、`AZURE_SUBSCRIPTION_ID` | `deploy.sh` が `azd env new` で設定 | — | 環境名、リージョン、サブスクリプション。リソース名はこれらから導出される | [2.2](#22-生成される名前とスクリプトの入力)、[7.1](#71-azd-provision-の-already-exists) |
| `KIT_PUBLISHER_KID`、`KIT_PUBLISHER_PUBLIC_KEY_B64` | `preprovision` | — | `.azure/<env>/kit-publisher.pem` から導くキットのリリース鍵の ID と、固定する公開鍵 | [4.7](#47-リモート-state-の制限) |
| `SERVICE_APP_IMAGE_NAME`、`SERVICE_ORACLE_IMAGE_NAME` | `preprovision`（`""`）、その後 `azd deploy` | — | 配置したイメージ | — |
| Terraform の出力（`AZURE_RESOURCE_GROUP`、`*_PORTAL_URL`、`*_JOB` など） | プロビジョニング後に azd | — | フック、スクリプト、5 節のコマンドが読む | — |

「自分」は[設定ファイル](#21-設定ファイル)または `deploy.sh` に渡す変数を指す。`deploy.sh` は `GITHUB_REPO`、`HOSTED_AGENT_PRINCIPALS`、`SANDBOX_DISK_IMAGE` も渡された場合に反映する。azd 環境に秘密情報は書き込まない。

### 2.4 デモ用の単独利用者の免除（デモ専用）

`DEMO_SINGLE_USER=on` は、人間のアカウントが1つしか用意できないデモのためにある。他の選択肢と異なり、人と人の職務分離という統制を**緩める**。設定しなければ、`preprovision` と Terraform は同一の `REQUESTER_UPN`・`APPROVER_UPN`・`CAB_MEMBER_UPN` と、`REQUESTER_UPN` と同じ `LEGACY_EXPERT_UPN` を拒否する。`deploy.sh` は、1 つのアカウントで実行できるよう既定でこれを有効にしている。統制されたデプロイでは、[設定ファイル](#21-設定ファイル)で `DEMO_SINGLE_USER=` と別人の UPN を設定する。

| 層 | `on` のときの効果 |
| --- | --- |
| `preprovision` | 同一のUPNを受け入れる。空の `APPROVER_UPN`／`CAB_MEMBER_UPN`／`LEGACY_EXPERT_UPN` を `REQUESTER_UPN` で補い、警告を表示する |
| Terraform | 1人に人間のロール一式をすべて与え、重複する（利用者、ロール）の割り当ては省く。アプリとジョブに `FACTORY_DEMO_SINGLE_USER=true` を設定する |
| アプリケーション | 実行の申請者が発行したSimPermit、自分の run のカタログのレビュー、自分の証跡のレビュー、自分が作成したスナップショットへの判断を許可し、`SoDWaivedDemo`（outcome `waived`）として監査に記録する。新しいスナップショットは `cab_quorum: 1` と `sod_waiver: SoDWaivedDemo` をダイジェストに固定する。全ページにデモのバナーを表示する |

- 変わらないこと：エージェントとマネージドIDは、引き続き承認・受理・判断の記録ができない。結果は引き続きオラクルが判定する。SimPermitの範囲・期限・本番対象の確認は維持する。
- 評価ハーネスは `FACTORY_DEMO_SINGLE_USER` を取り除くため、`factory eval` は厳格な職務分離を測定し続ける。`PermitSelfIssued` や `SelfApproval` の拒否を期待するクラウドE2Eの確認は、このモードでは成り立たない。
- デモ環境の結果は、職務分離やCABの定足数の証跡にはならない。無効にするには `azd env set DEMO_SINGLE_USER ""` と別人のUPNを設定し、`azd provision` を実行する。
- `terraform test`（モックprovider）、shellcheck、ローカル試験でしか確認していない。このリポジトリでは配置していない。

## 3. ローカルの Terraform state でデプロイする

[1 節](#1-前提条件端末とテナントごとに-1-回)の後、リポジトリ直下で実行する。時刻値を設定するのは 1 行目だけである。任意の 2 行目は計画を表示し、3 行目は同じ環境をデプロイする。

```bash
export DEPLOY_DATE="$(date +%y%m%d)"
./scripts/azd/deploy.sh local --preview
./scripts/azd/deploy.sh local
```

[設定ファイル](#21-設定ファイル)を使うには、両方のコマンドに `--settings .azure/deploy.env` を付ける。スクリプトは次を行う。

1. ツール、Azure CLI と azd のサインイン、Terraform の `azuread` provider が再利用する Azure CLI のトークンを Microsoft Graph が受け付けることを確認する。
2. `DEPLOY_DATE` から `ENV_NAME` を導き、`azd env new` で azd 環境を作る（既にあれば、サブスクリプションが Azure CLI のものと一致することを確認してから選択する）。環境が既にリモート state を使っている場合は停止する。
3. [設定](#21-設定ファイル)を反映し、結果の値を表示する。
4. `--preview` 付きの場合は、`preprovision` フック（`azd provision --preview` はフックを実行しない）と `azd provision --preview` を実行して停止する。付けない場合は `azd up` を実行する。`azd up` は Terraform でインフラを作成し、ACR で app と oracle のイメージをビルドし、フックを通じて配置する。`preprovision` が `.azure/<env>/`（git 管理外）にキットのリリース鍵を生成し、`predeploy` がキットに署名し、`postdeploy` が同じイメージを他のアプリとジョブへ展開する。環境の最初の `azd up` はイメージができる前にプロビジョニングするため、本物のイメージが必要な設定（フェデレーションのモニターの `/readyz` による liveness プローブ）がこの時点では入らない。そのためスクリプトは最初のデプロイの後にもう一度 `azd provision` を実行する。その後の再実行では繰り返さない。
5. ローカルの Terraform state がリソースを追跡していることと、各ポータルの `/healthz` が `200` を返すこと（約 2 分間再試行する）を確認し、環境名と次の手順を表示する。

スクリプトが停止したら、原因を解消してから同じシェルで同じコマンドを再実行する。`DEPLOY_DATE` が同じ環境を選び、渡した設定だけが変わる。新しいシェルや日付が変わった後は、先に `export DEPLOY_DATE=<スクリプトが表示した値>` を実行する。続いて [5 節](#5-デプロイ後)へ進む。

`.azure/<env>/` は削除しない。Terraform の状態とキットのリリース鍵の唯一のコピーがここにある。後で別の端末から続けるには、[環境をリモート state へ移す](#44-既存の環境をリモート-state-へ移すまたは戻す)か、[検証だけを続ける](#54-別の端末から検証だけを続ける)。

## 4. リモートの Terraform state でデプロイする

### 4.1 仕組み

azd 環境は `TFSTATE_STORAGE_ACCOUNT` を設定することで、Azure Blob Storage の [azurerm バックエンド](https://developer.hashicorp.com/terraform/language/backend/azurerm)にオプトインする。このバックエンドは Blob のリースで状態をロックし、別の端末から運用を続けられるようにする。オプトインしない環境はローカル state のままになる。

- [provider.conf.json](./provider.conf.json) はバックエンド設定のテンプレート。azd は `infra/*.tf` のいずれかが `backend "azurerm"` を宣言しているときだけこれを読み、azd 環境の値を代入して `terraform init --backend-config` に渡す（[azd のドキュメント](https://learn.microsoft.com/ja-jp/azure/developer/azure-developer-cli/use-terraform-for-azd#enable-remote-state)）。azd 環境ごとに、共有する 1 つのコンテナー内の、`TFSTATE_KEY`（既定は `<AZURE_ENV_NAME>.tfstate`）という名前の Blob を使う。テンプレートは `TFSTATE_CONTAINER`（`tfstate`）、`TFSTATE_KEY`、`TFSTATE_SUBSCRIPTION_ID`（`AZURE_SUBSCRIPTION_ID`）に `sync` と同じ既定値を適用する。このため、`sync` がまだ値を保存していなくても、フックを実行しないコマンドが `terraform init` に空の値を渡すことはない。
- `infra/backend.tf` は生成物で git 管理外。`preprovision` と `predown` のフックが実行する [tfstate.sh](../scripts/azd/tfstate.sh) の `sync` は、選択中の環境に `TFSTATE_STORAGE_ACCOUNT` が設定されていればこれを書き出し、なければ削除する。そのため 1 つのチェックアウトで環境ごとに異なる方式を使える。また、`.azure/<env>/infra/.terraform/` にキャッシュされたバックエンド設定が一致しなくなった場合は破棄する。このファイルはリソースの状態を含まない。
- `backend.tf` にバックエンドの設定を手で書かない。`sync` が `azd provision` と `azd down` の前に毎回このファイルを上書きまたは削除し、ファイルはコミットされず、`--backend-config` で渡した値がブロック内の値より優先される。`key` を固定すると、すべての azd 環境が 1 つの状態を共有することにもなる。Azure CLI 認証（`use_cli`）は azurerm バックエンドの既定なので設定しない。
- オプトインした環境に、リソースを追跡するローカル状態が残っている場合はプロビジョニングを止める。これにより Terraform が空のリモート状態に対して計画を立てることはない。
- リモートの `sync` は、準備完了を表示する前に Azure CLI の Entra ID 認証で Blob 一覧取得も確認する。`bootstrap` は成功表示前、`migrate`／`pull-local` は Terraform 初期化前に同じ確認を行う。ローカルの `sync` は Azure を呼び出さない。

`tfstate.sh` のサブコマンド：`bootstrap`（状態用アカウントを作成または強化し、この環境をオプトインする）、`sync`（`infra/backend.tf` を書き出すか削除する。フックが実行する）、`migrate`（既存のローカル状態をリモートのバックエンドへ送る）、`pull-local`（リモート状態をローカルへ書き戻してオプトアウトする）。

### 4.2 新規デプロイ

[1 節](#1-前提条件端末とテナントごとに-1-回)の後、リポジトリ直下で実行する。3 節と同じく、時刻値を設定するのは 1 行目だけである。

```bash
export DEPLOY_DATE="$(date +%y%m%d)"
./scripts/azd/deploy.sh remote --preview
./scripts/azd/deploy.sh remote
```

[設定ファイル](#21-設定ファイル)を使うには、両方のコマンドに `--settings .azure/deploy.env` を付ける。共有ではなく環境専用の状態用アカウントにするには、ファイルで `TFSTATE_DEDICATED=on` にする。計画にはバックエンドが必要なため、`--preview` の時点で状態用アカウントを作成する。スクリプトは次の手順を行い、最初に失敗した確認で停止する。アクセスのエラーは [4.6 節](#46-バックエンドのアクセス確認と-403-の切り分け)で扱う。

1. 3 節と同じく、ツール、Azure CLI と azd のサインイン、Microsoft Graph へのアクセスを**確認する**。
2. 3 節と同じく、`DEPLOY_DATE` から名付けた**環境を作成または選択する**。既存の環境がローカル state でプロビジョニングされていれば停止する。その場合は代わりに [`migrate`](#44-既存の環境をリモート-state-へ移すまたは戻す) で移す。
3. まだオプトインしていない環境について、**状態の保存先を選ぶ**。`TFSTATE_KEY=ama-capstone.<ENV_NAME>.tfstate` とし、`TFSTATE_DEDICATED=on` なら [2.2](#22-生成される名前とスクリプトの入力) の名前で専用のアカウントとリソースグループを指定する。なければ `bootstrap` が共有アカウントを使う。
4. `./scripts/azd/tfstate.sh bootstrap` で**バックエンドを準備**し、`TFSTATE_STORAGE_ACCOUNT` が設定され `infra/backend.tf` が生成されたことを確認する。新規環境で `migrate` を実行することはない。

   `bootstrap` は Azure CLI を使い、何度実行しても同じ結果になるため、再実行しても安全である。専用のリソースグループと StorageV2 アカウントを作り、共有キーによるアクセスの無効化（Entra ID のみ）、TLS 1.2、HTTPS のみ、匿名 Blob アクセスの禁止、Blob のバージョン管理、Blob とコンテナーの 30 日間の論理的な削除、`CanNotDelete` ロックを設定する。`tfstate` コンテナーと、[azd リモート環境](#43-別の端末から運用する)用の `migration-resilience-factory` コンテナーを作成し、サインイン中のユーザーにアカウントの `Storage Blob Data Contributor` を付与し（ロール割り当てを作成する権限が必要）、Blob アクセスを確認してから `TFSTATE_*` の値を設定して `infra/backend.tf` を生成する。空の state Blob の手動アップロードは不要で、Terraform が状態を保存するときに作成する。

   **新規の状態用アカウントは、`OPERATOR_IP` にかかわらず、公開ネットワークアクセス有効・すべての送信元 IP を許可する設定を要求する**。これはネットワーク接続を許可するだけで、匿名アクセスではない。適切な Blob データロールを持つ Entra ID が引き続き必要になる。`bootstrap` は新規アカウントの実際の公開アクセスとファイアウォールの既定アクションを再取得し、Azure Policy などによって `Enabled`／`Allow` 以外に変更されていれば停止する。組織ポリシーで拒否された場合は停止し、管理者と承認済みのアクセス方法を調整する。既存のアカウントには強化設定を再適用するが、公開アクセス、ファイアウォールの既定値、IP／VNet ルールは変更せず、`OPERATOR_IP` も追加しない。既存の閉域状態用アカウントは、その Private Endpoint に到達できるネットワークから利用できる。任意の `azd config set state.remote...` の行も表示する。これは [4.3 節](#43-別の端末から運用する)で扱う。
5. **設定を反映**し、`TFSTATE_*` を含む結果の値を表示する。
6. **計画またはデプロイする。** `--preview` 付きの場合は、この環境の `sync` を実行する `preprovision` フックと `azd provision --preview` を実行して停止する。新規環境の計画はリソースの作成だけになるはずである。付けない場合は `azd up` を実行し、最初のデプロイでは 3 節と同じくもう一度 `azd provision` を実行する。
7. 内容を読み出さずに state Blob が存在することと、各ポータルの `/healthz` が `200` を返すことを**検証する**。Blob の存在はアプリケーションの正常動作や受け入れを証明しないため、[5 節](#5-デプロイ後)へ進む。

3 節と同じく、失敗を解消したら同じシェルで同じコマンドを再実行する。プロビジョニング後に `TFSTATE_KEY` を変更したり、生成される `infra/backend.tf` を手編集したりしない。

### 4.3 別の端末から運用する

別の運用担当者には、状態用アカウントの `Storage Blob Data Contributor`、`az login` のセッション、同じ azd 環境の値、キットのリリース鍵のコピーが必要になる。

1. ロール割り当てを作成できる人がロールを付与する（元の環境で実行し、UPN を置き換える）。

   ```bash
   az role assignment create --assignee "<operator-upn>" --role "Storage Blob Data Contributor" \
     --scope "$(az storage account show --subscription "$(azd env get-value TFSTATE_SUBSCRIPTION_ID)" \
       -g "$(azd env get-value TFSTATE_RESOURCE_GROUP)" -n "$(azd env get-value TFSTATE_STORAGE_ACCOUNT)" --query id -o tsv)"
   ```

2. `.azure/<env>/kit-publisher.pem` を別の経路で別の端末の同じパスへコピーし、`chmod 600` を実行する。環境が既に公開鍵を固定しているのにファイルがない場合、`preprovision` は鍵を入れ替えずに停止する。

3. azd 環境の値を次のいずれかの方法で復元する。
   - **azd リモート環境（推奨）。** 状態用アカウントを通じて `.env` と `config.json` を共有する。端末上のすべての azd プロジェクトに効く azd のグローバル設定で、コンテナーは既定で azd プロジェクト名になる。両方の端末で設定する（[azd のドキュメント](https://learn.microsoft.com/ja-jp/azure/developer/azure-developer-cli/remote-environments-support)）。

     ```bash
     azd config set state.remote.backend AzureBlobStorage
     azd config set state.remote.config.accountName "<TFSTATE_STORAGE_ACCOUNT>"
     # ローカルにないリモート環境をコピーする
     azd env select "<env>"
     ```

   - **手で設定する。** `azd env new <env> --location japaneast --subscription <subscription-id>` を実行し、元の環境と同じ `TFSTATE_*` の値を設定し、同じ[設定ファイル](#21-設定ファイル)を反映する（元の端末の `azd env get-values` と比べる）。値が異なると、次のプロビジョニングでデプロイが変わる。

4. 何かを変更する前に、バックエンドを準備して計画を確認する。

   ```bash
   ./scripts/azd/tfstate.sh sync
   sh ./scripts/azd/preprovision.sh
   azd provision --preview
   ```

   確認：計画に想定外の変更がない。

### 4.4 既存の環境をリモート state へ移す、または戻す

ローカル state でプロビジョニングした環境を移すには、`.azure/<env>/` がある端末で次を実行する。デプロイしたシェルでは `ENV_NAME` が設定済みである。新しいシェルでは、先に `azd env list` が表示する名前を設定する（例：`ENV_NAME=cap6-261108`）。

```bash
azd env select "${ENV_NAME:?set ENV_NAME to a name from azd env list}"
# 状態用アカウントを作成または再利用し、この環境をオプトインする
./scripts/azd/tfstate.sh bootstrap
# 既存のローカル状態を送る
./scripts/azd/tfstate.sh migrate
sh ./scripts/azd/preprovision.sh && azd provision --preview
```

`migrate` は、リモートの Blob がリソースを追跡していない場合に限り `.azure/<env>/infra/terraform.tfstate` を送り、系譜（lineage）とリソース数を確認してから、ローカルのファイルを `terraform.tfstate.migrated` に改名する。`azd provision --preview` で想定外の変更がないことを確かめたら、そのコピーを削除する。既定のキーを使わない場合は、`bootstrap` の前に `azd env set` で `TFSTATE_KEY` を設定する。

オプトアウトするには、`pull-local` がリモート状態をローカル状態へ書き戻し、`TFSTATE_STORAGE_ACCOUNT` を空にする。リモートの Blob はそのまま残る。

```bash
./scripts/azd/tfstate.sh pull-local
```

### 4.5 既存の状態用アカウントと state キー

既存の状態用アカウント（たとえば他の Terraform プロジェクトと共有しているもの）を使うには、`bootstrap` を実行せずに値を設定し、自分にそのアカウントの `Storage Blob Data Contributor` を付与する。`TFSTATE_CONTAINER`、`TFSTATE_KEY`、`TFSTATE_SUBSCRIPTION_ID` が空の場合は、`sync` が既定値を設定する。

```bash
azd env set TFSTATE_STORAGE_ACCOUNT "<account>"
# tfstate.sh では必須
azd env set TFSTATE_RESOURCE_GROUP "<resource-group-of-the-account>"
azd env set TFSTATE_CONTAINER "<container>"
# 任意。既定は <AZURE_ENV_NAME>.tfstate
azd env set TFSTATE_KEY "ama-capstone.$(azd env get-value AZURE_ENV_NAME).tfstate"
# この環境に既にローカル状態があるなら migrate
./scripts/azd/tfstate.sh sync
```

キーには、同じコンテナー内の他の Terraform ルートや azd 環境が使っていない名前を選ぶ。2 つの構成が 1 つのキーに書き込むと、互いの状態を上書きする。キーは英数字、`.`、`_`、`-` からなり、`/` で区切った階層にもできる。`TFSTATE_KEY` は最初のリモートでのプロビジョニングより前に設定する。後から変えると Terraform は別の（空かもしれない）状態を参照し、すべてのリソースを作り直す計画を立てる。キーを変えるには、`pull-local` を実行し、`TFSTATE_KEY` を変更し、`TFSTATE_STORAGE_ACCOUNT` を再設定してから `migrate` を実行する。

### 4.6 バックエンドのアクセス確認と 403 の切り分け

管理プレーンの成功は Blob データプレーンへの接続を証明しない。ARM でアカウント、コンテナー、ロール割り当てを作成できても、Terraform の Blob リクエストが拒否される場合がある。アクセス確認は `--auth-mode login` で最大 1 個の Blob を一覧取得し、結果の件数だけを要求する。Blob 名や状態の内容は表示しない。一覧取得のアクセスだけを確認するもので、状態の書き込み、Blob リース、プロビジョニング成功を証明するものではない。

- 新規アカウントの実際の設定が `Enabled`／`Allow` 以外なら、管理者対応が必要なことを表示して bootstrap を停止する。スクリプトはポリシーの変更、例外作成、ネットワーク設定の繰り返し強制を行わない。
- Blob 確認が失敗したら CLI のエラーを保持し、後続の Terraform 操作より前に停止する。Azure CLI のサインイン、`Storage Blob Data Contributor`、公開アクセス、ファイアウォール、Private Endpoint の経路と DNS を確認する。公開アクセス無効は、`defaultAction=Allow`、RBAC の待機、Shared Key の有効化では解消しない。[Microsoft の 403 切り分けガイド](https://learn.microsoft.com/en-us/troubleshoot/azure/azure-storage/blobs/authentication/storage-troubleshoot-403-errors)を参照する。
- bootstrap が新しいデータロールを付与した直後だけ、`AuthorizationPermissionMismatch` を合計最大 6 回、試行間隔 10 秒で再試行する。ネットワーク障害やその他の認証エラーは再試行しない。ロールの反映にさらに時間がかかる場合は、アクセスを確認してから bootstrap を再実行する必要がある。
- bootstrap が失敗しても、作成済みリソースが残る場合がある。自動削除や状態の移行は行わない。移行成功後のネットワークエラーを解消するためだけに `migrate` を再実行したり、状態を削除したりしない。
- 既存アカウントのネットワーク設定は維持する。組織ポリシーが公開アクセスを無効化する場合は、管理者が承認したポリシー変更、または承認済みの閉域アクセス経路が必要になる。このコード変更だけでは、既存の無効化されたアカウントは復旧しない。

### 4.7 リモート state の制限

- 状態には、Easy Auth が使う Entra アプリケーションのパスワードを含む秘密情報が入る。アカウントの Blob を読める人は誰でもこれを読めるため、データロールは環境をプロビジョニングしてよい運用担当者だけに付与する。
- キットのリリース鍵（`.azure/<env>/kit-publisher.pem`）は共有されない。別の経路でコピーする（[4.3 節](#43-別の端末から運用する)）。環境が既に公開鍵を固定しているのにファイルがない場合、`preprovision` は鍵を入れ替えずに停止する。
- 組織の Azure Policy がストレージアカウントを閉域アクセスに強制する場合がある。その場合は、アカウントのプライベートエンドポイントに到達できるネットワークから Terraform を実行する。
- `azd env refresh` と `azd provision --preview` はフックを実行せずに Terraform を実行する。このため、最後の `sync` が残した `infra/backend.tf` をそのまま使い、それが別の環境用である場合もある。環境を切り替えた後や新しく作成した後は、先に `./scripts/azd/tfstate.sh sync`（または `preprovision` フック）を実行する。
- アクセス確認は Azure CLI のプリンシパルを使う。Terraform が別の資格情報（たとえば `ARM_CLIENT_ID` とクライアントシークレット、またはマネージド ID）を使う場合、CLI の一覧取得成功はそのプリンシパルの権限を証明しない。
- 更新したネットワークの既定値とアクセス確認は、[CLI スタブの回帰テスト](../tests/test_tfstate.py)でローカル検証する。2026-12-05 に、共有の状態用アカウント（公開アクセス `Enabled`/`Allow`）とデモ用の単独利用者の設定で `deploy.sh remote` を実行し、参照環境をプロビジョニングした（3 節の手順 4 の 2 回目のプロビジョニングは、このとき手動で実行した）。state の blob には 208 リソースがあり、すべてのポータルの `/healthz` が `200` を返し、その後の `azd provision --preview` は変更なしだった。これはこのアカウントでバックエンドが動くことを示すが、アプリケーションの受け入れの証拠ではなく、Private Endpoint 経由でのみ到達できる状態用アカウントは試していない。Azure の読み取り調査では、ポリシーによって公開アクセスが無効化され、Private Endpoint がなく、Blob 一覧取得が拒否されるアカウントを確認した。この失敗はリモートバックエンドの配置成功の証拠ではない。

## 5. デプロイ後

### 5.1 ブラウザーでのサインインに必要な管理者の同意（環境ごとに 1 回）

ポータルのサインインは Microsoft Graph の `openid profile email User.Read` を要求する。利用者自身の同意が制限されたテナントでは「管理者の承認が必要」と表示され、サインインできない。Azure CLI はこのアプリに事前承認済みのため、`cloud_e2e.py` は同意がなくても動く。同意はテナントの全利用者に効くが、対象はこの環境のアプリ登録（`app-<env>-factory`）だけである。そのため、管理者が環境ごとに 1 回、次の手順で行う。

1. 「Microsoft Entra ロール」で、クラウドアプリケーション管理者（またはグローバル管理者）を有効化する（[1.1](#11-pim-でロールを有効化する)）。常時割り当ての場合と、デプロイ時に有効化したロールがまだ有効な場合は不要。
2. 次のコマンドで同意を作成する（テナントを置き換える）。最初の 2 行は、ロールをトークンに反映し、サブスクリプションを選び直すためのものである。有効化した後にサインイン済みなら省く。
3. 作業後は PIM でロールを非アクティブ化する。

```bash
az logout && az login --tenant "<tenant>.onmicrosoft.com"
az account set --subscription "$(azd env get-value AZURE_SUBSCRIPTION_ID)"
SP=$(az ad sp show --id "$(azd env get-value FACTORY_APP_CLIENT_ID)" --query id -o tsv)
# Microsoft Graph
GRAPH=$(az ad sp show --id 00000003-0000-0000-c000-000000000000 --query id -o tsv)
az rest --method POST --url https://graph.microsoft.com/v1.0/oauth2PermissionGrants \
  --body "{\"clientId\":\"$SP\",\"consentType\":\"AllPrincipals\",\"resourceId\":\"$GRAPH\",\"scope\":\"openid profile email User.Read\"}"
# AllPrincipals / openid profile email User.Read を確認
az rest --method GET --url "https://graph.microsoft.com/v1.0/oauth2PermissionGrants?\$filter=clientId eq '$SP'" \
  --query "value[].{type:consentType,scope:scope}"
```

ロールがないまま実行すると `Authorization_RequestDenied`（Insufficient privileges）で失敗する。管理センターの「エンタープライズアプリケーション」→対象アプリ→「アクセス許可」→「管理者の同意を与えます」でも代用できる。同意後に `AADSTS50105` が出る場合は、その利用者にアプリロールが割り当てられていない（`REQUESTER_UPN`／`APPROVER_UPN` を確認）。

### 5.2 正常性の確認と検証

`deploy.sh` は既にポータルを 1 回確認している。後で再確認するには次を実行する（コマンドは選択中の azd 環境を使う）。

```bash
for v in BANK_A_PORTAL_URL BANK_B_PORTAL_URL FED_PORTAL_URL; do
  curl -s -o /dev/null -w "$v %{http_code}\n" "$(azd env get-value "$v")/healthz"
done
```

各ポータルで `200` を確認してから、`postdeploy` が表示した URL を開く。正常な応答は受け入れを意味しない。通しの検証と証拠の収集（`evidence_run.py`、`cloud_e2e.py`、評価・probe・restore のジョブ）は[検証計画の 11 章](../docs/validation.ja.md#11-azureの配置から証拠を集める)にある。2回目以降のリリースと、その検査と切り戻し（`release.sh`）は、[運用ガイドの5章](../docs/operations.ja.md#5-リリース)にある。

### 5.3 オプトイン機能の追加手順

これらの手順は、[設定ファイル](#21-設定ファイル)で対応する選択肢を有効にした場合だけ必要になる。設計と既知の不足は [infra/README.ja.md](./README.ja.md#エージェント実行基盤の選択肢オプトイン) にある。いずれも最後に設定ファイルを編集し、同じ `DEPLOY_DATE` とモードで `deploy.sh` を再実行する。これで既存の環境を再びプロビジョニングしてデプロイする。

- **AI ゲートウェイの閉域化。** APIM はプライベートエンドポイントが存在してからでないと公開アクセスを無効にできないため、`AI_GATEWAY=apim` での 1 回目のデプロイの後、設定ファイルで `AI_GATEWAY=apim-private` に変えて再実行する。

  ```bash
  ./scripts/azd/deploy.sh local --settings .azure/deploy.env
  ```

  リモート state の環境では `local` の代わりに `remote` を使う。

- **ホステッドエージェント**（`AGENT_HOST=foundry-hosted`。[hosted-agents](./hosted-agents/azure.yaml) から、銀行ごとに 1 つの azd 環境）。メイン環境からイメージをビルドし、エージェント用の azd 環境から配置する。

  ```bash
  az acr build -r "$(azd env get-value AZURE_CONTAINER_REGISTRY_NAME)" -t "factory-hosted:$(git rev-parse --short HEAD)" --target hosted .
  cd infra/hosted-agents && azd env new hosted-bank-a
  azd deploy
  ```

  イメージは同じコードで、ゴールデンカタログを含まない。`azd deploy` の前に [azure.yaml](./hosted-agents/azure.yaml) に記載の値を設定する。`azd ai agent` 拡張が必要。その後リポジトリ直下に戻り、設定ファイルに `HOSTED_AGENT_PRINCIPALS="bank-a:a1:…;bank-a:a2:…;bank-a:a5:…"` を追加して `deploy.sh` を再実行する。

- **サンドボックス**（`DRILL_HOST=aca-sandbox`）：`--build-arg FACTORY_EXTRAS=sandbox` でイメージを作り、そのダイジェストからサンドボックスの CLI／SDK でディスクイメージを作成し、設定ファイルに `SANDBOX_DISK_IMAGE=<id>` を追加して `deploy.sh` を再実行する。

### 5.4 別の端末から検証だけを続ける

`.azure/<env>/` がない端末でも、配置済みのリソースから値を読み出して azd の環境値だけを復元すれば、評価ジョブの起動・証拠の回収・E2E を続けられる。Terraform の状態は復元されないため、[リモート state](#43-別の端末から運用する) を使う環境でない限り、この環境で `azd provision`／`azd up` を実行しない。

サブスクリプションに配置済みの azd 環境名を一覧し、続ける環境の名前を `ENV_NAME` に設定する。

```bash
az group list --query "[?tags.\"azd-env-name\"].{env:tags.\"azd-env-name\", rg:name}" -o table
```

```bash
ENV_NAME="<配置済みの azd 環境名>"; RG="rg-$ENV_NAME"
azd env new "$ENV_NAME" --location japaneast --subscription "$(az account show --query id -o tsv)" --no-prompt
azd env set AZURE_RESOURCE_GROUP "$RG"
azd env set FACTORY_APP_CLIENT_ID "$(az containerapp auth show -g "$RG" -n "ca-$ENV_NAME-bank-a-portal" --query identityProviders.azureActiveDirectory.registration.clientId -o tsv)"
for a in bank-a bank-b fed; do azd env set "$(echo "${a}_PORTAL_URL" | tr a-z- A-Z_)" "https://$(az containerapp show -g "$RG" -n "ca-$ENV_NAME-$a-portal" --query properties.configuration.ingress.fqdn -o tsv)"; done
azd env set LOG_ANALYTICS_WORKSPACE_ID "$(az monitor log-analytics workspace list -g "$RG" --query '[0].customerId' -o tsv)"
# 新しいチェックアウトでは必須（ないとオラクルの試験が Incomplete で失敗する）
uv run factory kit fetch-schemas
```

## 6. 削除

`DEPLOY_DATE` を export したシェルで実行する（新しいシェルでは、スクリプトが表示した値を export するか、`azd env list` が表示する名前を `ENV_NAME` に設定する）。

```bash
./scripts/azd/deploy.sh down
```

スクリプトは環境を選択してから次を行う。

1. `azd down --force --purge` を実行する。`azd provision` と同じローカルまたはリモートの state で `terraform destroy` を実行する（`predown` フックが `sync` を実行する）。
2. [`leftovers.sh check`](#71-azd-provision-の-already-exists) を実行する。残骸があれば報告し、残りの手順の後にエラーで終了する。一覧を確認して `./scripts/azd/leftovers.sh purge` を実行する。
3. リモート state：この環境の state Blob を削除する。状態用アカウントが、`deploy.sh` がこの環境の名前で作った専用のもの（リソースグループ `rg-tfstate-<ENV_NAME>`）であれば、`CanNotDelete` ロックを外してそのリソースグループを削除する。他の環境の状態を保持する共有の状態用アカウントは削除しない。
4. `.azure/<env>/`（環境の値とキットのリリース鍵）は残す。環境が他で不要になったら削除する：`rm -rf ".azure/<env>"`。

- azurerm provider は destroy 時に論理削除された Key Vault と AI Services を完全に削除する（[providers.tf](./providers.tf)）ため、名前を再利用できる。論理削除のまま残ったものは `leftovers.sh check` が報告する。`DEFENDER_FOR_AI=on` の場合、`azd down` は Defender for AI を**サブスクリプション全体**で Free に戻す。
- リソースグループや `.azure/<env>/` だけを削除しない。いくつかのリソースはリソースグループより長く残り、同じ名前の次の環境が "already exists" で失敗する（[7.1 節](#71-azd-provision-の-already-exists)）。

## 7. トラブルシューティング

### 7.1 `azd provision` の "already exists"

Azure 上のリソースを環境の state が追跡していない場合、Terraform は `a resource with the ID "…" already exists - to be managed via Terraform this resource needs to be imported into the State` で停止する。リソース名は決定的である。`local.token` はサブスクリプション、`AZURE_ENV_NAME`、`AZURE_LOCATION` から導出される（`main.tf` を参照）。このため、この 3 つの値が同じ新しい環境は、以前の環境と同じ ID を対象にする。`deploy.sh` は環境に日付で名前を付けるため、別の日のデプロイではこれを避けられる。同じ日なら、`deploy.sh down` が残骸を確認し、別の `ENV_NAME` で避けられる。観測した原因は次の 2 つである。

- **同名の以前の環境の残骸。** 以前の環境を `azd down` ではなく、リソースグループやローカル state の削除で片付けた場合に起きる。いくつかのリソースはリソースグループと一緒には消えない。`azurerm_policy_definition.regional_models_only` はサブスクリプションスコープにある。リソースグループの予算（`budget-<env>`）も残ることを確認した。診断設定（`diag`）も残る場合がある。Microsoft は、同名で作り直したリソースが削除済みリソースの診断設定を引き継ぐ場合があると説明している（[トラブルシューティング記事](https://learn.microsoft.com/en-us/troubleshoot/azure/partner-solutions/diagnostic-settings)）。Activity Log で診断設定の最後の `write` と対象の削除・再作成の時刻を比較する。引き継がれた設定では、再作成後に新しい `write` がない場合がある。ログの欠落だけでは作成の経緯を確定できない。
- **Azure では作成が完了したが、Terraform が失敗として記録した作成。** たとえば `pe-ais-<env>` は作成されたが、Cognitive Services のプライベートエンドポイント接続が `GatewayTimeout` と `IfMatchPreconditionFailed` を返した。Terraform はエンドポイントを記録せず、AI アカウントの `privateEndpointConnections` も空だった。

[leftovers.sh](../scripts/azd/leftovers.sh) は、選択中の環境について Azure とそのローカルまたはリモートの Terraform state を比べ、これらのオブジェクトを見つける。

```bash
# 読み取りのみ。残骸があれば終了コード 1
./scripts/azd/leftovers.sh check
# check が示すものを確認のうえ削除（--yes で確認を省く）
./scripts/azd/leftovers.sh purge
./scripts/azd/leftovers.sh delete-untracked "<エラーに出たリソース ID>"
```

`check` は、ポリシー定義、予算、論理削除された Key Vault・AI Services・API Management、`diag` 診断設定、Entra アプリケーション `app-<env>-factory` を探す。`purge` はリソースグループを削除せず、Entra アプリケーションは自分が所有者の場合だけ削除する。`delete-untracked` は、state が追跡していないことを確認してから、環境のリソースグループ内のリソースを 1 つ削除する。診断設定では Terraform の `<対象 ID>|diag` と ARM の `<対象 ID>/providers/Microsoft.Insights/diagnosticSettings/diag` の両形式を受け付ける。どちらも state と照合し、対象リソースではなく設定だけを削除する。

手で切り分ける手順:

1. state にアドレスがないことを確認する。ローカル state では `jq -r '.resources[].type' .azure/<env>/infra/terraform.tfstate` を実行する。リモート state では、環境のバックエンドで `terraform state list` を実行する。競合した ID がいつ誰によって書き込まれたかは Activity Log で確認する。
2. 残骸または中途半端に作成されたリソースは削除する。たとえば `az monitor diagnostic-settings delete --name diag --resource <対象 ID>`、`az consumption budget delete --budget-name budget-<env> -g rg-<env>` を使う。ポリシー定義は、参照する割り当てがないことを確認してから `az policy definition delete -n <name>` で削除する。プライベートエンドポイントは `az network private-endpoint delete` で削除する。その後 `azd provision` を再実行すると、Terraform が構成から作り直す。
3. 既存リソースを残す必要があり、かつ構成と一致する場合に限り、削除せず import する。その環境で azd が使うのと同じ state、`TF_DATA_DIR`、`main.tfvars.json` を使う。

引き継がれた AI の `diag` が `ai.tf` と一致する場合（想定する Log Analytics ワークスペース、`audit` ログと `AllMetrics` が有効）は、ログを中断しないよう import を優先する。**ローカル state** では、対象の環境を選択し、他の Terraform 操作が実行されていないことを確認してから、リポジトリ直下で次を実行する。

```bash
ENV_NAME="$(azd env get-value AZURE_ENV_NAME)"
ENV_INFRA="$(pwd)/.azure/$ENV_NAME/infra"
./scripts/azd/tfstate.sh sync
export TF_DATA_DIR="$ENV_INFRA/.terraform"
export ARM_SUBSCRIPTION_ID="$(azd env get-value AZURE_SUBSCRIPTION_ID)"
terraform -chdir=infra init -input=false
# 秘密情報を含むバックアップは git の対象外に置く。以前のバックアップを上書きしない。
test ! -e "$ENV_INFRA/terraform.tfstate.before-ai-diag-import" &&
  cp -p "$ENV_INFRA/terraform.tfstate" "$ENV_INFRA/terraform.tfstate.before-ai-diag-import" &&
  chmod 600 "$ENV_INFRA/terraform.tfstate.before-ai-diag-import" &&
  terraform -chdir=infra import -input=false \
    -state="$ENV_INFRA/terraform.tfstate" -var-file="$ENV_INFRA/main.tfvars.json" \
    azurerm_monitor_diagnostic_setting.ai "<target ID>|diag"
terraform -chdir=infra plan -input=false \
  -state="$ENV_INFRA/terraform.tfstate" -var-file="$ENV_INFRA/main.tfvars.json" \
  -target=azurerm_monitor_diagnostic_setting.ai
```

この一致する設定について、対象を限定した plan が変更なしになることを確認する。これはデプロイ全体の検証ではない。import 成功後に `azd provision --preview` で全体の計画を確認し、続けて `azd provision` を実行する。import 自体が変更するのは state であり、Azure リソースではない。**リモート state** では、[4 節](#4-リモートの-terraform-state-でデプロイする)に従って選択した環境のバックエンドを初期化し、`terraform state pull` を安全にバックアップしてから、上記の import と plan の `-state` を省く。リモート環境の import をローカルファイルに対して実行しない。

import で `ai_users` または `all_identities` の `Invalid for_each argument` が出る場合は、修正済みの構成に更新する。ロール割当のキーは `var.banks` とワーカー分離の選択肢から導出し、リソース属性は値だけに使う。既存のロール割当アドレスを維持したまま import 時にキーが確定する。回避のためにロール割当を作成・削除しない。

予防には、環境を `deploy.sh down` で削除する（[6 節](#6-削除)）。その `azd down` は `terraform destroy` を実行し、これらのリソースも削除する。リソースグループを直接削除した場合は、環境名を再利用する前に上記の残骸を削除するか、別の `DEPLOY_DATE` または `ENV_NAME` で新しい環境をデプロイする。state は手で編集しない。

### 7.2 その他の既知のエラー

| 症状 | 対処 |
| --- | --- |
| VNet 統合の Container Apps 環境で `AllowBringYourOwnPublicIpAddress` が未登録と表示される | `az feature register --namespace Microsoft.Network --name AllowBringYourOwnPublicIpAddress`、続いて `az provider register -n Microsoft.Network` を実行し、`azd provision` をやり直す |
| `preprovision`：`REQUESTER_UPN, APPROVER_UPN and CAB_MEMBER_UPN must be different people` | [設定ファイル](#21-設定ファイル)で別人の UPN を設定する。デモなら `DEMO_SINGLE_USER=on` |
| `preprovision`：`LEGACY_EXPERT_UPN must differ from REQUESTER_UPN` | [設定ファイル](#21-設定ファイル)で別人の専門家を設定する。デモなら `DEMO_SINGLE_USER=on` |
| run が理由 `CatalogReviewRequired` の `WaitingForHuman` のまま止まる | A1 後の想定どおりの停止。[レガシー専門家](#legacyexpert-ロール)がカタログのレビューを記録し、その後運用者が SimPermit を指定して run を再開する。レビューできる人がいなければ `LEGACY_EXPERT_UPN` を設定して再度デプロイする |
| `preprovision`：`kit-publisher.pem is missing but <env> already pins a kit release public key` | 元の端末から鍵をコピーする（[4.3](#43-別の端末から運用する)）か、`azd env set KIT_PUBLISHER_PUBLIC_KEY_B64 ""` で意図して入れ替える |
| macOS で `deploy.sh: missing sha256sum` や `base64 does not support -w0` | `brew install coreutils`。スクリプトが `PATH` に追加する |
| `deploy.sh: sign in first` や `azd is not signed in` | [1 節](#1-前提条件端末とテナントごとに-1-回) |
| `deploy.sh: Microsoft Graph rejected the cached Azure CLI token`、または Terraform の `Finding user with UPN` … `401` `InvalidAuthenticationToken: Continuous access evaluation resulted in challenge`（`TokenCreatedWithOutdatedPolicies`） | キャッシュされたトークンが、ロール・PIM・ポリシーの変更より前に発行されている。`az logout && az login` の後、同じコマンドを再実行する。計画の段階で失敗しており、何も変更されていない |
| `deploy.sh: <env> uses subscription …` | 表示どおり `az account set --subscription <id>` を実行して再実行する |
| `deploy.sh: <env> uses remote state`／`was provisioned with local state` | 環境が既に使っている方式で実行するか、[移す](#44-既存の環境をリモート-state-へ移すまたは戻す) |
| `deploy.sh: deployed, but a portal is not healthy` | 時間をおいて再確認し（[5.2](#52-正常性の確認と検証)）、Container App のログを確認する |
| 手動のコマンドを貼り付けたときの `zsh: command not found: #` や、余分な `#` の引数 | `setopt interactivecomments` |
| `tfstate: cannot list <account>/<container> using Entra ID` | [4.6 節](#46-バックエンドのアクセス確認と-403-の切り分け) |
| デプロイ後の `azd provision --preview` が `azurerm_container_app.fed_monitor` に `liveness_probe` を追加する計画を示す | 2 回目のプロビジョニングを行わない以前の `deploy.sh` でデプロイした環境である（[3 節](#3-ローカルの-terraform-state-でデプロイする)の手順 4）。`sh ./scripts/azd/preprovision.sh && azd provision --preview` を実行し、変更がこれだけであることを確認してから `azd provision` を実行する |
| 環境を切り替えた後、`azd provision --preview` が別の state に対して計画を立てる | `deploy.sh <mode> --preview` を使うか、先に `./scripts/azd/tfstate.sh sync` を実行する（[4.7](#47-リモート-state-の制限)） |
| 初回デプロイで `creating Scheduled Query Rule` … `api-errors` … `Failed to resolve table or column expression named 'ContainerAppConsoleLogs_CL'` | このテーブルは最初のコンソールログが届いたときに Azure が作るため、アラートの作成時にはまだない。現在のアラートは作成時のクエリ検証を省く。以前の版で起きた場合は、更新して同じコマンドを再実行する。何も削除しなくてよい |
| ブラウザーのサインインで「管理者の承認が必要」や `AADSTS50105` が出る | [5.1 節](#51-ブラウザーでのサインインに必要な管理者の同意環境ごとに-1-回) |
