# Azure へのデプロイ（azd＋Terraform）

[English](./DEPLOY.md) | 日本語

このリポジトリを Azure にデプロイする担当者に向けて、前提条件、すべての設定、ローカル state とリモート state それぞれの手順、デプロイ後の作業、削除、トラブルシューティングをまとめています。デプロイの手順書はこのガイドだけです。

デプロイの作業は、[deploy.sh](../scripts/azd/deploy.sh) という 1 つのスクリプトがすべて行います。スクリプトは azd 環境を作成して設定を反映し、リモートの Terraform state を選んだ場合はその準備も済ませてから、`azd up` を実行して結果を確認します。環境の削除にも同じスクリプトを使います。

関連する情報は、次の場所にあります。

- 構成と Terraform のファイル：[infra/README.ja.md](./README.ja.md)
- デプロイでリソースを作成する順序：[図 13](../docs/images/13-resource-dependencies.ja.drawio.svg)
- 作成されるすべての接続：[図 14](../docs/images/14-connectivity-map.ja.drawio.svg)
- デプロイ後の検証と証拠の収集：[検証計画の 11 章](../docs/validation.ja.md#11-azure環境から証拠を集める)

環境やリソースの名前は、すべて 1 つの日付から決まります。デプロイごとに `DEPLOY_DATE`（`YYMMDD` 形式の日付）を 1 回だけ設定すると、スクリプトがその値から環境名 `cap6-YYMMDD` を導出し、リモート state を使う場合は専用の状態用アカウント（state を保存するストレージアカウント）の名前も導出します（[2.2 節](#22-生成される名前とスクリプトの入力)）。そのため、同じシェルで実行するコマンドは、計画、デプロイ、失敗後の再実行、削除のどれも同じ環境を対象とします。また、別の日にデプロイすれば、以前の環境のリソースと名前が衝突することもありません（[7.1 節](#71-azd-provision-で-already-exists-と表示される場合)）。

このガイドは手順を説明するもので、ここでデプロイを実施したことの証拠ではありません。ローカルテスト、[スクリプトのスタブテスト](../tests/test_deploy.py)、`terraform test` に合格しても、デプロイが成功するとは限りません。

Copilot SDK ハーネスへ移行する場合は、次の点に注意してください。

- [会社の profile と Agent／Skill の定義](../docs/agent-harness.ja.md)はイメージに同梱されます。対応する runtime は、サービスの起動時ではなくイメージのビルド時にダウンロードして検証します。
- エージェントの調整に使っていた旧設定の `AOAI_DEPLOYMENT`、`BUDGET_MAX_*`、`LLM_TIMEOUT_S`／`LLM_MAX_RETRIES` は削除し、代わりに profile を使います。エンドポイント、承認済みのモデルデプロイ、マネージド ID は、引き続きデプロイの設定に残します。
- `factory.hosted/v2` に対応するため、ワーカーのイメージとオプトインのホステッドエージェントのイメージは同時に更新します。信頼できるスナップショットがない未完了の既存 run は続行できないため、新しい run を作成してください。
- 新しい Azure サービスは必要ありません。なお、この移行のデプロイはここでは行っていません。

## 手順の選び方

| | [ローカル state（3 節）](#3-ローカルの-terraform-state-でデプロイする) | [リモート state（4 節）](#4-リモートの-terraform-state-でデプロイする) |
| --- | --- | --- |
| コマンド | `./scripts/azd/deploy.sh local` | `./scripts/azd/deploy.sh remote` |
| Terraform state の保存先 | 作業端末の `.azure/<env>/infra/terraform.tfstate`（git の管理対象外） | Azure Storage アカウント内の Blob（azurerm バックエンド。Blob のリースでロック） |
| 後から `azd provision`／`azd down` を実行できる人 | この端末で作業する人だけ | 状態用アカウントの `Storage Blob Data Contributor` と、同じ `TFSTATE_*` の値を持つ運用担当者 |
| 追加の Azure リソース | なし | 状態用アカウント（既定ではサブスクリプション内で共有。環境専用にもできる） |
| 主な用途 | 短期間のデモや試用の環境 | 複数の運用担当者で共有する環境、長期間維持する環境 |

どちらの手順でも、使う[設定](#2-デプロイの設定入力を-1-か所に集約)は同じです。CI（`terraform init -backend=false`）と `deploy.yml`（`azd deploy` のみ）は、どちらを選んでも影響を受けません。また、キットのリリース鍵（`.azure/<env>/kit-publisher.pem`）は、どちらの場合もデプロイを実行した端末に残ります。

## 1. 前提条件（端末とテナントごとに 1 回）

- ツール：Azure CLI、azd、Terraform、uv、OpenSSL、curl が必要です。フックで `sha256sum` と `base64 -w0` を使うため、macOS では GNU coreutils（`brew install coreutils`）も必要です。Homebrew で入れた coreutils は `deploy.sh` が自動で `PATH` に追加し、足りないツールがあればメッセージを表示して停止します。
- Azure の権限：サブスクリプションでリソース、Azure RBAC のロール割り当て、ポリシー定義を作成できる権限が必要です。**所有者**、または**共同作成者**と**ユーザー アクセス管理者**の両方が該当します。共同作成者だけではロール割り当てもポリシーも作成できず、ロールベースのアクセス制御管理者ではポリシーを作成できません。
- Entra ID の権限：アプリ登録を作成し、管理者の同意を与えられる**クラウドアプリケーション管理者**（またはグローバル管理者）が必要です。
- Azure と Entra ID のロールは、デプロイと削除を行うたびに、両方とも有効になっている必要があります。Privileged Identity Management（PIM）で一時的に有効化しても構いません（[1.1](#11-pim-でロールを有効化する)）。
- `WORKER_IDENTITY=split` を使う場合は、Entra のセキュリティグループを作成できる権限も必要です。
- 担当者：統制されたデプロイには **2 人の人間のアカウント**が必要です。ウェーブを承認する場合は、CAB の定足数が別人 2 名なので、3 人必要になります。これに加えて、申請者とは別の[レガシー専門家](#レガシー専門家のロールlegacyexpert)も必要です。アカウントが 1 つしかないデモでは[デモ用の単独利用者の免除](#24-デモ用の単独利用者の免除デモ専用)を使えますが、統制された構成とは見なせません。

### 1.1 PIM でロールを有効化する

ロールが常時割り当てられている場合、この節の作業は必要ありません。割り当てが「資格がある」状態の場合は、サインインする前に有効化します。Azure のロールと Entra のロールは別々の一覧に表示されるため、それぞれ有効化してください。

1. [Microsoft Entra 管理センター](https://entra.microsoft.com)で「ID ガバナンス」→「Privileged Identity Management」→「自分のロール」を開きます。
2. **「Microsoft Entra ロール」**で、クラウドアプリケーション管理者を有効化します（[Microsoft の手順](https://learn.microsoft.com/ja-jp/entra/id-governance/privileged-identity-management/pim-how-to-activate-role)）。
3. **「Azure リソース」**で、デプロイ先のサブスクリプションの所有者（または共同作成者とユーザー アクセス管理者の両方）を有効化します（[Microsoft の手順](https://learn.microsoft.com/ja-jp/entra/id-governance/privileged-identity-management/pim-resource-roles-activate-your-roles)）。
4. 有効期間は、デプロイに続けて[管理者の同意](#51-ブラウザーでのサインインに必要な管理者の同意環境ごとに-1-回)まで終えられる長さにします。組織で承認が必要な場合は、各ロールが有効と表示されるまで待ってください。
5. サインインは、ロールを有効化した**後に**行います（[1.2](#12-サインインする)）。Azure CLI ですでにサインインしている場合は、先に `az logout` を実行してください。有効化の前に発行されたトークンにはロールが反映されていないことがあり、`401` で拒否されることもあります（[7.2](#72-その他の既知のエラー)）。

デプロイと同意が終わったら、「自分のロール」で両方のロールを非アクティブ化します。再デプロイや[削除](#6-削除)を行うときは、その前にもう一度有効化してください。

### 1.2 サインインする

リポジトリのルートで、端末ごとに 1 回サインインします。トークンの期限が切れたときや、ロールを有効化した後は、もう一度実行してください。

```bash
az login
az account show --query "{subscription:name, id:id, user:user.name}" -o table
azd config set auth.useAzCliAuth true
uv sync --frozen
```

テナントは `az login --tenant <tenant-id>` で、デプロイ先のサブスクリプションは `az account set --subscription <subscription-id>` で選びます。`auth.useAzCliAuth` は、Azure CLI のサインイン情報を azd でも使うためのグローバル設定です。代わりに `azd auth login` を使うこともできます。どちらかの CLI でサインインしていない場合、スクリプトは停止します。

このガイドの後半には、`#` で始まるコメントを含む、手動実行用のコマンドブロックがあります。zsh に貼り付ける場合は、先に `setopt interactivecomments` を実行してください。`deploy.sh` を実行するコマンドでは、この準備は必要ありません。

## 2. デプロイの設定（入力を 1 か所に集約）

デプロイに渡した入力は、最終的にすべて azd 環境の値（`.azure/<env>/.env`）として保存されます。この値を、[main.tfvars.json](./main.tfvars.json) が Terraform に渡し、[azure.yaml](../azure.yaml) のフックも読み取ります。値を書き込むのは `deploy.sh` だけなので、設定は環境変数または 1 つの設定ファイルで `deploy.sh` に渡してください。azd 環境の値ではない Terraform 変数（`budget_amount`、`banks`、`models`、`egress_lockdown` など）には、[variables.tf](./variables.tf) の既定値が使われます。

### 2.1 設定ファイル

設定を渡さずに `deploy.sh` を実行すると、任意機能をすべて無効にした、1 アカウントのデモ（`DEMO_SINGLE_USER=on`）がデプロイされます。設定を変えるときは、1 つのファイルに書いて `--settings` で渡してください。次のファイルには、すべての設定を既定値とともに記載しています。ファイルを作成したら、値を編集して使います。`.azure/` は git の管理対象外なので、ファイルはローカルにだけ残ります。

```bash
cat > .azure/deploy.env <<'EOF'
# 人と職務分離
# "on" = 1 つのアカウントが人間のロールをすべて持つ（デモ専用、職務分離を免除）。"" = 統制あり
DEMO_SINGLE_USER=on
# 1 人目：申請者・運用者・PMO。空ならサインイン中の利用者
REQUESTER_UPN=
# 2 人目（統制あり：必須、別人）：CAB・銀行内監査・SimPermit 発行
APPROVER_UPN=
# 3 人目（統制あり：任意、別人）：2 人目の CAB。ウェーブの承認に必要
CAB_MEMBER_UPN=
# レガシー専門家（統制あり：1 人目と別人。空なら全 run が A1 後に停止）：全銀行で A1 カタログを確認する
LEGACY_EXPERT_UPN=
# ネットワーク
# 空 = プライベートエンドポイントのみ。またはデータプレーンのファイアウォールに許可する自分の IPv4
OPERATOR_IP=
# モデルの処理場所："" | apac-datazone  -- 新しいモデル、APAC データゾーン、合成データ専用。in-country -- Regional Standard のみ
MODEL_PROCESSING=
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

たとえば統制されたデプロイでは、`DEMO_SINGLE_USER=` として値を空にし、`APPROVER_UPN`、`CAB_MEMBER_UPN`、`LEGACY_EXPERT_UPN` を記入します。ファイルを使わず、`AI_GATEWAY=apim ./scripts/azd/deploy.sh local` のように環境変数で渡すこともできます。ファイルを渡した場合、ファイルに書かれている名前についてはファイルの値が優先されます。

設定の反映方法は、環境が新規か既存かによって異なります。

- **新しい**環境には、すべての設定を反映します。値を渡していない設定には、上の既定値を使います。
- **既存の**環境に再実行や後からの変更を行う場合は、ファイルまたはコマンドラインで渡した設定だけを反映し、ほかの値は変えません。環境の設定を常にファイルだけで管理できるように、毎回同じファイルを渡してください。
- 設定の規則は、`preprovision` フックが検査します。免除を使っていない場合、UPN が重複しているときや、`LEGACY_EXPERT_UPN` が `REQUESTER_UPN` と同じときは、デプロイを拒否します。一方、`APPROVER_UPN`、`CAB_MEMBER_UPN`、`LEGACY_EXPERT_UPN` が空の場合は警告を出すだけです。そのままデプロイすると承認者がいない環境になり、専門家が空なら A1 から先へ進める run もありません。この状態は、値を設定して再度デプロイするまで続きます。

#### レガシー専門家のロール（LegacyExpert）

アプリケーションは、baseline を含むすべての新規 run を A1 の後で停止させます。`Bank.<bank>.LegacyExpert` ロールを持つ人が、カタログの固定された digest と状態のバージョンを確認するまで、run は先に進みません。[identity.tf](./identity.tf) では、このロールを利用者だけに割り当てられる（**User-only**）アプリロールとして定義し、全銀行で `LEGACY_EXPERT_UPN` の利用者だけに割り当てています。

免除を使わない場合、専門家は申請者と別人でなければなりません。この条件は、`preprovision`、Terraform の変数検証、アプリケーションの 3 か所で確認しており、アプリケーションは自分の run に対するレビューを `SelfApproval` として拒否します。この設定を使えるのは、別途承認を受けた人の専門家だけです。マネージド ID やエージェントにロールを割り当てたり、Operator や Auditor のロールがあることから専門家と見なしたり、この確認を迂回したりしないでください。`DEMO_SINGLE_USER=on` の場合は、値が空なら `preprovision` が申請者を設定し、アプリケーションはそのレビューを `SoDWaivedDemo` として監査に記録します。このレビューは、独立した専門家によるレビューとは見なせません。

専門家は、`Approved` または `Returned` を、理由や訂正とともに記録します。run を再開するのは運用者であり、専門家や MCP bridge ではありません。再開には、別人が発行した有効な SimPermit が必要です。ソースや profile を変更した場合は、新しい run を作成してください。ローカルでは、架空の利用者 `expert` を使ってこの役割を試せます。

2026-12-12 には、デモ用の免除を有効にした参照環境にこの確認工程をデプロイしました。サインイン中の利用者にロールを割り当てた状態で `cloud_e2e.py` を実行し、すべての run が `CatalogReviewRequired` で停止すること、レビューを記録できること（HTTP 201）、その後に再開できることを確認しています。ただし、独立して承認された別の専門家によるレビューは未実施です。2026-12-12 より前に Azure で撮影した画面は、この確認工程を導入する前のものです。

### 2.2 生成される名前とスクリプトの入力

日付として指定する値は `DEPLOY_DATE` だけです。設定されていない場合は、スクリプトが `date +%y%m%d` を 1 回実行して値を決めます。同じシェルで続けて実行するコマンドや、日付が変わった後の再実行でも同じ値を使えるように、自分で export しておいてください。

1 つの日付に対応する環境は 1 つです。同じ端末で同じ日付を使って実行すると、新しい環境は作られず、既存の環境に対する作業の続きになります。同じ日に 2 つ目の環境を作る場合や、複数の人が同じ日に 1 つのサブスクリプションへデプロイする場合は、`ENV_NAME` も設定してください（例：`ENV_NAME=cap6-261108b`。15 文字以内）。

| 名前 | 導出元 | 例（`DEPLOY_DATE=261108`） |
| --- | --- | --- |
| azd 環境 `ENV_NAME` | `cap6-` ＋ `DEPLOY_DATE` | `cap6-261108`（リソースグループ `rg-cap6-261108`） |
| state の Blob `TFSTATE_KEY`（リモート） | `ama-capstone.<ENV_NAME>.tfstate` | `ama-capstone.cap6-261108.tfstate` |
| 専用の状態用アカウント（リモート、`TFSTATE_DEDICATED=on`） | `sttfstate` ＋ `DEPLOY_DATE` ＋ `<サブスクリプション>/<ENV_NAME>` の SHA-256 の 16 進 8 文字（アカウント名は世界で一意にする必要があるため） | `sttfstate261108` ＋ 16 進 8 文字 |
| 専用の状態用アカウントのリソースグループ | `rg-tfstate-<ENV_NAME>` | `rg-tfstate-cap6-261108` |

このほか、スクリプトには次の入力を渡せます。いずれも任意です。

| 入力 | 既定値 | 用途 |
| --- | --- | --- |
| `ENV_NAME` | `DEPLOY_DATE` から導出 | 以前に作成した環境などを、名前で直接指定する。英小文字、数字、連続しないハイフンを使い、英字で始まる 2〜15 文字にする（`ca-<env>-bank-a-portal` の上限が 32 文字のため） |
| `AZURE_LOCATION` | `japaneast` | 新しい環境のリージョン |
| `AZURE_SUBSCRIPTION_ID` | Azure CLI のサブスクリプション | 新しい環境のサブスクリプション。既存の環境では、Azure CLI のサブスクリプションと一致している必要がある |
| `TFSTATE_KEY` | `ama-capstone.<ENV_NAME>.tfstate` | state の Blob 名。指定できるのは、最初にリモート state でデプロイする前だけ |
| `--preview` | 無効 | 計画だけを確認する。`preprovision` フックと `azd provision --preview` を実行して停止する |
| `--settings FILE` | なし | [2.1](#21-設定ファイル) の設定ファイルを読み込む |

### 2.3 azd 環境の値の一覧

| azd 環境の値 | 設定する人または処理 | 値（既定値） | 効果 | 詳細 |
| --- | --- | --- | --- | --- |
| `REQUESTER_UPN` | 自分（[2.1](#21-設定ファイル)）。空の場合は `preprovision` がサインイン中の利用者を設定 | UPN | 1 人目：銀行の運用者と、連合の PMO（申請者） | [2.4](#24-デモ用の単独利用者の免除デモ専用) |
| `APPROVER_UPN` | 自分 | UPN（`""` の場合は警告） | 2 人目：CAB メンバー、銀行内の監査担当者、SimPermit を発行するレジリエンス担当者。免除を使わない場合は、申請者と別人にする | [2.4](#24-デモ用の単独利用者の免除デモ専用) |
| `CAB_MEMBER_UPN` | 自分 | UPN（`""` の場合は警告） | 3 人目：2 人目の CAB メンバー。ウェーブの承認には、別人 2 名の CAB メンバーが必要 | [2.4](#24-デモ用の単独利用者の免除デモ専用) |
| `LEGACY_EXPERT_UPN` | 自分。免除を使う場合、空なら `preprovision` が申請者を設定 | UPN（`""` の場合は警告） | レガシー専門家：全銀行の `Bank.<bank>.LegacyExpert`。A2 に進む前に、各 run の A1 カタログを確認する。免除を使わない場合は、申請者と別人にする。空の場合は、すべての run が `CatalogReviewRequired` で停止する | [レガシー専門家のロール](#レガシー専門家のロールlegacyexpert) |
| `DEMO_SINGLE_USER` | 自分 | `""`、`on`（`deploy.sh` の既定は `on`） | 担当者間の職務分離を免除する、デモ専用の設定。統制を緩める | [2.4](#24-デモ用の単独利用者の免除デモ専用) |
| `OPERATOR_IP` | 自分。`preprovision` が `""` を設定 | `""` または IPv4 | データプレーンのファイアウォールで許可する、デプロイ担当者の IPv4。`""` の場合はプライベートエンドポイントのみ（組織のポリシーによって、設定にかかわらず強制される場合がある）。状態用アカウントには適用しない | — |
| `MODEL_PROCESSING` | 自分 | `""`、`apac-datazone`、`in-country` | モデルが要求を処理する場所。空の場合は APAC データゾーンの `gpt-6.3-astra`（合成データ専用）、`in-country` の場合は Regional Standard の `gpt-4.1-mini` を使う | [モデルの処理場所](./README.ja.md#モデルの処理場所) |
| `FACTORY_RUNTIME_POLICY` | 自分 | `""`、`default` | 同梱の実行時ポリシーをエージェントに適用する | [ガバナンスの追加機能](./README.ja.md#ガバナンスの追加機能オプトイン) |
| `AI_GATEWAY` | 自分 | `""`、`apim`、続いて `apim-private` | モデルのエンドポイントの前段に、APIM StandardV2 のゲートウェイを置く | [ガバナンスの追加機能](./README.ja.md#ガバナンスの追加機能オプトイン)、[5.3](#53-オプトイン機能の追加手順) |
| `DEFENDER_FOR_AI` | 自分 | `""`、`on` | **サブスクリプション全体**で Defender for AI プランを有効にする。`azd down` を実行すると、サブスクリプション全体が Free に戻る | [ガバナンスの追加機能](./README.ja.md#ガバナンスの追加機能オプトイン) |
| `MODEL_GUARDRAILS` | 自分 | `""`、`prompt-shields` | すべてのモデルデプロイに、遮断型の RAI ポリシーを適用する | [エージェント実行基盤の選択肢](./README.ja.md#エージェント実行基盤の選択肢オプトイン) |
| `WORKER_IDENTITY` | 自分 | `""`、`split` | 銀行ごとのワーカーに、専用のマネージド ID を割り当てる | [エージェント実行基盤の選択肢](./README.ja.md#エージェント実行基盤の選択肢オプトイン) |
| `AGENT_HOST` | 自分 | `""`、`foundry-hosted` | 銀行ごとに Foundry プロジェクトを作成し、ワーカーからホステッド A1・A2・A5 を呼び出す | [エージェント実行基盤の選択肢](./README.ja.md#エージェント実行基盤の選択肢オプトイン)、[5.3](#53-オプトイン機能の追加手順) |
| `HOSTED_AGENT_PRINCIPALS` | 自分（ホステッドエージェントの作成後） | `<bank>:<a1\|a2\|a5>:<client_id>:<principal_id>;…` | ホステッドエージェントに、モデルとオラクルへのアクセスを許可する | [5.3](#53-オプトイン機能の追加手順) |
| `DRILL_HOST` | 自分 | `""`、`aca-sandbox` | 銀行ごとにサンドボックスグループ（プレビュー）を作成する | [エージェント実行基盤の選択肢](./README.ja.md#エージェント実行基盤の選択肢オプトイン)、[5.3](#53-オプトイン機能の追加手順) |
| `SANDBOX_DISK_IMAGE` | 自分（デプロイ後） | ディスクイメージ ID | サンドボックスで使うディスクイメージ。指定がない場合は、事前検査で実行を止める | [5.3](#53-オプトイン機能の追加手順) |
| `GITHUB_REPO` | `preprovision`（`git remote origin` から取得）、または自分 | `owner/repo` | GitHub Actions OIDC のフェデレーション資格情報を作成する。`""` の場合は作成しない | — |
| `TFSTATE_STORAGE_ACCOUNT` | `deploy.sh`（専用の場合、[2.2](#22-生成される名前とスクリプトの入力)）または `bootstrap` | `sttfstate` ＋サブスクリプションから導出した 16 進 12 文字 | リモート state を有効にする設定を兼ねた、状態用アカウントの名前 | [4](#4-リモートの-terraform-state-でデプロイする) |
| `TFSTATE_RESOURCE_GROUP` | `deploy.sh`（専用の場合）または `bootstrap` | `rg-tfstate-migration-resilience-factory` | 状態用アカウントのリソースグループ | [4](#4-リモートの-terraform-state-でデプロイする) |
| `TFSTATE_CONTAINER` | `bootstrap`／`sync` | `tfstate` | Terraform state を保存するコンテナー | [4](#4-リモートの-terraform-state-でデプロイする) |
| `TFSTATE_KEY` | `deploy.sh`、または `bootstrap`／`sync` | `deploy.sh`：`ama-capstone.<ENV_NAME>.tfstate`。それ以外：`<AZURE_ENV_NAME>.tfstate` | この環境の state の Blob 名。コンテナー内で一意にし、最初にリモート state でプロビジョニングした後は変更しない | [4.5](#45-既存の状態用アカウントと-state-キー) |
| `TFSTATE_SUBSCRIPTION_ID` | `bootstrap`／`sync` | `AZURE_SUBSCRIPTION_ID` | 状態用アカウントのサブスクリプション | [4](#4-リモートの-terraform-state-でデプロイする) |
| `TFSTATE_LOCATION` | 自分（任意。デプロイ前に `azd env set` で設定） | `AZURE_LOCATION`（未設定なら `japaneast`） | リージョン。`bootstrap` がリソースを作成するときだけ使う | [4](#4-リモートの-terraform-state-でデプロイする) |
| `AZURE_ENV_NAME`、`AZURE_LOCATION`、`AZURE_SUBSCRIPTION_ID` | `deploy.sh`（`azd env new` を使用） | — | 環境名、リージョン、サブスクリプション。リソース名はこの値から導出する | [2.2](#22-生成される名前とスクリプトの入力)、[7.1](#71-azd-provision-で-already-exists-と表示される場合) |
| `KIT_PUBLISHER_KID`、`KIT_PUBLISHER_PUBLIC_KEY_B64` | `preprovision` | — | `.azure/<env>/kit-publisher.pem` から取得する、キットのリリース鍵の ID と固定する公開鍵 | [4.7](#47-リモート-state-の制限) |
| `SERVICE_APP_IMAGE_NAME`、`SERVICE_ORACLE_IMAGE_NAME` | `preprovision`（`""`）、その後 `azd deploy` | — | デプロイしたイメージ | — |
| Terraform の出力（`AZURE_RESOURCE_GROUP`、`*_PORTAL_URL`、`*_JOB` など） | プロビジョニング後に azd | — | フック、スクリプト、5 節のコマンドで参照する | — |

「自分」とあるのは、[設定ファイル](#21-設定ファイル)、または `deploy.sh` に渡す変数で設定する値です。`GITHUB_REPO`、`HOSTED_AGENT_PRINCIPALS`、`SANDBOX_DISK_IMAGE` も、渡された場合は `deploy.sh` が反映します。azd 環境に秘密情報が書き込まれることはありません。

### 2.4 デモ用の単独利用者の免除（デモ専用）

`DEMO_SINGLE_USER=on` は、人のアカウントを 1 つしか用意できないデモで使う設定です。ほかの選択肢とは異なり、担当者間の職務分離という統制を**緩めます**。この設定がない場合、`preprovision` と Terraform は、`REQUESTER_UPN`、`APPROVER_UPN`、`CAB_MEMBER_UPN` の重複や、`REQUESTER_UPN` と同じ `LEGACY_EXPERT_UPN` を拒否します。`deploy.sh` では、アカウントが 1 つでも実行できるように、既定で有効にしています。統制されたデプロイを行う場合は、[設定ファイル](#21-設定ファイル)で `DEMO_SINGLE_USER=` とし、それぞれ別人の UPN を設定してください。

| 層 | `on` のときの効果 |
| --- | --- |
| `preprovision` | UPN の重複を受け入れる。`APPROVER_UPN`／`CAB_MEMBER_UPN`／`LEGACY_EXPERT_UPN` が空の場合は `REQUESTER_UPN` の値を設定し、警告を表示する |
| Terraform | 人が担うロールをすべて 1 人に割り当て、利用者とロールの組み合わせが重複する割り当ては省く。アプリと Job に `FACTORY_DEMO_SINGLE_USER=true` を設定する |
| アプリケーション | run の申請者が発行した SimPermit、自分の run に対するカタログのレビュー、自分の証拠のレビュー、自分が作成したスナップショットへの判断を許可し、`SoDWaivedDemo`（outcome `waived`）として監査に記録する。新しいスナップショットでは、`cab_quorum: 1` と `sod_waiver: SoDWaivedDemo` をダイジェストに含めて固定する。全ページにデモのバナーを表示する |

- 免除を使っても変わらない点があります。エージェントとマネージド ID は、引き続き承認、受け入れ、判断の記録を行えません。結果の判定は引き続きオラクルが行い、SimPermit についても、範囲、期限、本番環境を対象にしていないかの検査を続けます。
- 評価ハーネスは `FACTORY_DEMO_SINGLE_USER` を取り除いて動作するため、`factory eval` では引き続き厳格な職務分離を測定できます。一方、`PermitSelfIssued` や `SelfApproval` による拒否を期待するクラウド E2E の検査は、このモードでは成り立ちません。
- デモ環境の結果は、職務分離や CAB の定足数を満たしている証拠にはなりません。免除を無効にするには、`azd env set DEMO_SINGLE_USER ""` を実行し、それぞれ別人の UPN を設定してから `azd provision` を実行します。
- 動作は `terraform test`（モック provider）、shellcheck、ローカルテストで確認し、2026-12-12 以降は Azure の参照環境でも使っています（[結果](../docs/validation.ja.md#9-結果と完了判断)）。

## 3. ローカルの Terraform state でデプロイする

[1 節](#1-前提条件端末とテナントごとに-1-回)の準備が済んだら、リポジトリのルートで次のコマンドを実行します。日付の値を設定するのは 1 行目だけです。2 行目は計画を表示するためのもので、省略しても構いません。3 行目で、同じ環境をデプロイします。

```bash
export DEPLOY_DATE="$(date +%y%m%d)"
./scripts/azd/deploy.sh local --preview
./scripts/azd/deploy.sh local
```

[設定ファイル](#21-設定ファイル)を使う場合は、両方のコマンドに `--settings .azure/deploy.env` を付けてください。スクリプトは次の処理を行います。

1. 必要なツールがあること、Azure CLI と azd でサインインしていること、Azure CLI のトークンを Microsoft Graph が受け付けることを確認します。このトークンは、Terraform の `azuread` provider でも使われます。
2. `DEPLOY_DATE` から `ENV_NAME` を導出し、`azd env new` で azd 環境を作成します。すでに環境がある場合は、サブスクリプションが Azure CLI のものと一致することを確認してから選択します。環境がすでにリモート state を使っている場合は停止します。
3. [設定](#21-設定ファイル)を反映し、反映後の値を表示します。
4. `--preview` を付けた場合は、`preprovision` フックと `azd provision --preview` を実行して停止します（`azd provision --preview` だけではフックが実行されないため）。付けない場合は `azd up` を実行し、Terraform でインフラを作成した後、ACR で app と oracle のイメージをビルドして、フックを通じてデプロイします。フックのうち、`preprovision` は `.azure/<env>/`（git の管理対象外）にキットのリリース鍵を生成し、`predeploy` はキットに署名し、`postdeploy` は同じイメージをほかのアプリと Job にデプロイします。環境に対する最初の `azd up` では、イメージができる前にプロビジョニングを行うため、実際のイメージが必要な設定（連合の監視エンジンに対する、`/readyz` を使った liveness プローブ）をこの時点では反映できません。そこでスクリプトは、最初のデプロイの後に限り、`azd provision` をもう一度実行します。その後の再実行では、この処理を繰り返しません。
5. ローカルの Terraform state がリソースを追跡していることと、各ポータルの `/healthz` が `200` を返すことを確認します（約 2 分間再試行します）。最後に、環境名と次の手順を表示します。

スクリプトが途中で停止した場合は、原因を解消してから、同じシェルで同じコマンドを再実行してください。`DEPLOY_DATE` によって同じ環境が選ばれ、渡した設定だけが変更されます。新しいシェルを使う場合や日付が変わった場合は、先に `export DEPLOY_DATE=<スクリプトが表示した値>` を実行します。デプロイが終わったら [5 節](#5-デプロイ後)に進みます。

`.azure/<env>/` は削除しないでください。Terraform state とキットのリリース鍵は、ここにしか保存されていません。後で別の端末から作業を続けるには、[環境をリモート state へ移す](#44-既存の環境をリモート-state-へ移すまたは戻す)か、[検証だけを続ける](#54-別の端末から検証だけを続ける)方法があります。

## 4. リモートの Terraform state でデプロイする

### 4.1 仕組み

azd 環境に `TFSTATE_STORAGE_ACCOUNT` を設定すると、Azure Blob Storage の [azurerm バックエンド](https://developer.hashicorp.com/terraform/language/backend/azurerm)を使うようになります。このバックエンドは Blob のリースで state をロックし、別の端末からも運用を続けられるようにします。設定していない環境では、引き続きローカル state を使います。

- [provider.conf.json](./provider.conf.json) は、バックエンド設定のテンプレートです。`infra/*.tf` のいずれかに `backend "azurerm"` の宣言がある場合に限り、azd がこのファイルを読み込み、azd 環境の値を代入して `terraform init --backend-config` に渡します（[azd のドキュメント](https://learn.microsoft.com/ja-jp/azure/developer/azure-developer-cli/use-terraform-for-azd#enable-remote-state)）。state は 1 つの共有コンテナーに保存し、azd 環境ごとに、`TFSTATE_KEY`（既定は `<AZURE_ENV_NAME>.tfstate`）を名前とする Blob を使います。テンプレートでは、`TFSTATE_CONTAINER`（`tfstate`）、`TFSTATE_KEY`、`TFSTATE_SUBSCRIPTION_ID`（`AZURE_SUBSCRIPTION_ID`）に `sync` と同じ既定値を適用します。そのため、フックを実行しないコマンドを `sync` が値を保存する前に使っても、`terraform init` に空の値が渡ることはありません。
- `infra/backend.tf` は自動生成されるファイルで、git の管理対象外です。`preprovision` と `predown` のフックは [tfstate.sh](../scripts/azd/tfstate.sh) の `sync` を実行します。`sync` は、選択中の環境に `TFSTATE_STORAGE_ACCOUNT` が設定されていればこのファイルを書き出し、設定されていなければ削除します。これにより、1 つのチェックアウトの中でも、環境ごとに異なる方式を使えます。さらに、`.azure/<env>/infra/.terraform/` にキャッシュされたバックエンド設定が現在の設定と一致しなくなった場合は、キャッシュを破棄します。このキャッシュにリソースの state は含まれません。
- `backend.tf` にバックエンドの設定を手で書かないでください。`azd provision` と `azd down` の前には毎回 `sync` がファイルを上書きまたは削除しますし、ファイルはコミットされず、`--backend-config` で渡した値がブロック内の値より優先されます。また、`key` を固定で書くと、すべての azd 環境が 1 つの state を共有することになります。Azure CLI 認証（`use_cli`）は azurerm バックエンドの既定なので、設定していません。
- リモート state を有効にした環境に、リソースを追跡しているローカル state が残っている場合は、プロビジョニングを停止します。Terraform が空のリモート state をもとに計画を立てるのを防ぐためです。
- リモート state の場合、`sync` は準備完了を表示する前に、Azure CLI の Entra ID 認証で Blob の一覧を取得できることも確認します。同じ確認を、`bootstrap` は成功を表示する前に、`migrate`／`pull-local` は Terraform を初期化する前に行います。ローカル state の場合、`sync` が Azure を呼び出すことはありません。

`tfstate.sh` には次のサブコマンドがあります。

- `bootstrap`：状態用アカウントを作成するか、既存のアカウントのセキュリティ設定を強化し、この環境でリモート state を有効にする。
- `sync`：`infra/backend.tf` を書き出すか削除する。フックが実行する。
- `migrate`：既存のローカル state をリモートのバックエンドに送る。
- `pull-local`：リモート state をローカルにコピーして戻し、リモート state を無効にする。

### 4.2 新規デプロイ

[1 節](#1-前提条件端末とテナントごとに-1-回)の準備が済んだら、リポジトリのルートで次のコマンドを実行します。3 節と同じく、日付の値を設定するのは 1 行目だけです。

```bash
export DEPLOY_DATE="$(date +%y%m%d)"
./scripts/azd/deploy.sh remote --preview
./scripts/azd/deploy.sh remote
```

[設定ファイル](#21-設定ファイル)を使う場合は、両方のコマンドに `--settings .azure/deploy.env` を付けます。共有の状態用アカウントではなく環境専用のアカウントを使うときは、ファイルで `TFSTATE_DEDICATED=on` を設定してください。計画を立てるにはバックエンドが必要なので、状態用アカウントは `--preview` の時点で作成されます。

スクリプトは次の処理を順に行い、確認に失敗するとその時点で停止します。アクセスに関するエラーについては、[4.6 節](#46-バックエンドのアクセス確認と-403-の切り分け)を参照してください。

1. 3 節と同じく、必要なツール、Azure CLI と azd のサインイン、Microsoft Graph へのアクセスを確認します。
2. 3 節と同じく、`DEPLOY_DATE` から決まる名前の環境を作成または選択します。既存の環境がローカル state でプロビジョニングされている場合は停止するため、代わりに [`migrate`](#44-既存の環境をリモート-state-へ移すまたは戻す) で移してください。
3. リモート state をまだ有効にしていない環境では、state の保存先を決めます。`TFSTATE_KEY=ama-capstone.<ENV_NAME>.tfstate` を設定し、`TFSTATE_DEDICATED=on` の場合は、[2.2](#22-生成される名前とスクリプトの入力) に示した名前の専用アカウントとリソースグループも指定します。`TFSTATE_DEDICATED=on` でない場合は、`bootstrap` が共有アカウントを使います。
4. `./scripts/azd/tfstate.sh bootstrap` でバックエンドを準備し、`TFSTATE_STORAGE_ACCOUNT` が設定されていることと、`infra/backend.tf` が生成されたことを確認します。新規環境に対して `migrate` を実行することはありません。

   `bootstrap` は Azure CLI を使います。何度実行しても結果は同じなので、再実行しても問題ありません。最初に、専用のリソースグループと StorageV2 アカウントを作成します。アカウントには、共有キーによるアクセスの無効化（Entra ID のみ）、TLS 1.2、HTTPS のみ、匿名 Blob アクセスの禁止、Blob のバージョン管理、Blob とコンテナーの 30 日間の論理的な削除、`CanNotDelete` ロックを設定します。次に、`tfstate` コンテナーと、[azd リモート環境](#43-別の端末から運用する)で使う `migration-resilience-factory` コンテナーを作成し、サインイン中の利用者にアカウントの `Storage Blob Data Contributor` を付与します（ロール割り当てを作成できる権限が必要です）。最後に Blob へのアクセスを確認してから、`TFSTATE_*` の値を設定し、`infra/backend.tf` を生成します。state の Blob は Terraform が state を保存するときに作成するため、空の Blob を手動でアップロードする必要はありません。

   **新規の状態用アカウントでは、`OPERATOR_IP` の値にかかわらず、公開ネットワークアクセスを有効にし、すべての送信元 IP を許可する設定を要求します**。許可されるのはネットワーク接続であり、匿名アクセスではありません。アクセスするには、適切な Blob データロールを持つ Entra の ID が引き続き必要です。`bootstrap` は、新規アカウントに実際に適用された公開アクセスの設定とファイアウォールの既定アクションを読み直し、Azure Policy による変更などで `Enabled`／`Allow` になっていない場合は停止します。組織のポリシーで禁止されている場合は、作業を止めて、承認されたアクセス方法を管理者と調整してください。既存のアカウントに対しては、セキュリティを強化する設定を再適用しますが、公開アクセス、ファイアウォールの既定値、IP／VNet ルールは変更せず、`OPERATOR_IP` も追加しません。既存の閉域の状態用アカウントは、その Private Endpoint に到達できるネットワークから利用できます。`bootstrap` は、任意で使える `azd config set state.remote...` の行も表示します。使い方は [4.3 節](#43-別の端末から運用する)で説明します。
5. 設定を反映し、`TFSTATE_*` を含む反映後の値を表示します。
6. 計画またはデプロイを行います。`--preview` を付けた場合は、`preprovision` フック（この環境に対する `sync` を含みます）と `azd provision --preview` を実行して停止します。新規環境であれば、計画に含まれるのはリソースの作成だけになるはずです。付けない場合は `azd up` を実行し、最初のデプロイでは、3 節と同じく `azd provision` をもう一度実行します。
7. state の Blob が存在することを、内容を読み出さずに確認します。各ポータルの `/healthz` が `200` を返すことも確認します。Blob が存在していても、アプリケーションが正常に動作していることや、受け入れが済んだことの証明にはならないため、続けて [5 節](#5-デプロイ後)に進んでください。

失敗した場合は、3 節と同じく、原因を解消してから同じシェルで同じコマンドを再実行します。プロビジョニングした後に `TFSTATE_KEY` を変更したり、生成された `infra/backend.tf` を手で編集したりしないでください。

### 4.3 別の端末から運用する

別の運用担当者が作業するには、状態用アカウントの `Storage Blob Data Contributor`、`az login` のセッション、同じ azd 環境の値、キットのリリース鍵のコピーが必要です。

1. ロール割り当てを作成できる人が、ロールを付与します。元の環境で、UPN を置き換えて実行してください。

   ```bash
   az role assignment create --assignee "<operator-upn>" --role "Storage Blob Data Contributor" \
     --scope "$(az storage account show --subscription "$(azd env get-value TFSTATE_SUBSCRIPTION_ID)" \
       -g "$(azd env get-value TFSTATE_RESOURCE_GROUP)" -n "$(azd env get-value TFSTATE_STORAGE_ACCOUNT)" --query id -o tsv)"
   ```

2. `.azure/<env>/kit-publisher.pem` を、別の経路で新しい端末の同じパスにコピーし、`chmod 600` を実行します。環境がすでに公開鍵を固定しているのにこのファイルがない場合、`preprovision` は鍵を入れ替えずに停止します。

3. azd 環境の値を、次のどちらかの方法で復元します。
   - **azd リモート環境を使う（推奨）。** 状態用アカウントを通じて、`.env` と `config.json` を共有します。この設定は azd のグローバル設定なので、端末上のすべての azd プロジェクトに影響します。コンテナー名は、既定で azd プロジェクト名になります。両方の端末で設定してください（[azd のドキュメント](https://learn.microsoft.com/ja-jp/azure/developer/azure-developer-cli/remote-environments-support)）。

     ```bash
     azd config set state.remote.backend AzureBlobStorage
     azd config set state.remote.config.accountName "<TFSTATE_STORAGE_ACCOUNT>"
     # ローカルにないリモート環境をコピーする
     azd env select "<env>"
     ```

   - **手動で設定する。** `azd env new <env> --location japaneast --subscription <subscription-id>` を実行してから、元の環境と同じ `TFSTATE_*` の値を設定し、同じ[設定ファイル](#21-設定ファイル)を反映します。元の端末で `azd env get-values` を実行し、値を見比べてください。値が異なると、次のプロビジョニングでデプロイの内容が変わってしまいます。

4. 何かを変更する前に、バックエンドを準備して計画を確認します。

   ```bash
   ./scripts/azd/tfstate.sh sync
   sh ./scripts/azd/preprovision.sh
   azd provision --preview
   ```

   計画に想定外の変更がないことを確かめてください。

### 4.4 既存の環境をリモート state へ移す、または戻す

ローカル state でプロビジョニングした環境を移すには、`.azure/<env>/` がある端末で次のコマンドを実行します。デプロイに使ったシェルでは、`ENV_NAME` がすでに設定されています。新しいシェルを使う場合は、先に `azd env list` で表示される名前を設定してください（例：`ENV_NAME=cap6-261108`）。

```bash
azd env select "${ENV_NAME:?set ENV_NAME to a name from azd env list}"
# 状態用アカウントを作成または再利用し、この環境をオプトインする
./scripts/azd/tfstate.sh bootstrap
# 既存のローカル状態を送る
./scripts/azd/tfstate.sh migrate
sh ./scripts/azd/preprovision.sh && azd provision --preview
```

`migrate` が `.azure/<env>/infra/terraform.tfstate` を送るのは、リモートの Blob がリソースを追跡していない場合だけです。送った後は、系譜（lineage）とリソース数を確認し、ローカルのファイルを `terraform.tfstate.migrated` に改名します。`azd provision --preview` で想定外の変更がないことを確かめたら、このファイルは削除してください。既定以外のキーを使う場合は、`bootstrap` の前に `azd env set` で `TFSTATE_KEY` を設定しておきます。

ローカル state に戻すには、`pull-local` を実行します。リモート state をローカルにコピーし、`TFSTATE_STORAGE_ACCOUNT` を空にしますが、リモートの Blob はそのまま残します。

```bash
./scripts/azd/tfstate.sh pull-local
```

### 4.5 既存の状態用アカウントと state キー

ほかの Terraform プロジェクトと共有しているものなど、既存の状態用アカウントを使う場合は、`bootstrap` を実行する代わりに値を直接設定し、自分にそのアカウントの `Storage Blob Data Contributor` を付与します。`TFSTATE_CONTAINER`、`TFSTATE_KEY`、`TFSTATE_SUBSCRIPTION_ID` が空の場合は、`sync` が既定値を設定します。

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

キーには、同じコンテナーを使うほかの Terraform ルートや azd 環境と重複しない名前を選んでください。2 つの構成が同じキーに書き込むと、互いの state を上書きしてしまいます。キーに使える文字は、英数字、`.`、`_`、`-` で、`/` で区切って階層にすることもできます。

`TFSTATE_KEY` は、最初にリモート state でプロビジョニングする前に設定します。後から変えると、Terraform は別の state（空の場合もあります）を参照し、すべてのリソースを作り直す計画を立ててしまいます。キーを変える必要がある場合は、`pull-local` を実行し、`TFSTATE_KEY` を変更して `TFSTATE_STORAGE_ACCOUNT` を設定し直してから、`migrate` を実行してください。

### 4.6 バックエンドのアクセス確認と 403 の切り分け

管理プレーンの操作が成功しても、Blob のデータプレーンに接続できるとは限りません。ARM を通じてアカウント、コンテナー、ロール割り当てを作成できても、Terraform から Blob へのリクエストが拒否されることがあります。そこで、アクセス確認では `--auth-mode login` を使って最大 1 個の Blob を一覧で取得し、結果の件数だけを要求します。Blob 名や state の内容は表示しません。この確認でわかるのは一覧を取得できることだけで、state の書き込み、Blob のリース、プロビジョニングの成功までは証明できません。

- 新規アカウントに実際に適用された設定が `Enabled`／`Allow` 以外の場合、`bootstrap` は管理者の対応が必要であることを表示して停止します。スクリプトが、ポリシーを変更したり、例外を作成したり、ネットワーク設定を繰り返し強制したりすることはありません。
- Blob の確認に失敗した場合は、CLI のエラーをそのまま残し、後続の Terraform 操作の前に停止します。Azure CLI のサインイン、`Storage Blob Data Contributor`、公開アクセス、ファイアウォールのルール、Private Endpoint の経路と DNS を確認してください。公開アクセスが無効になっている場合は、`defaultAction=Allow` の設定、RBAC の反映待ち、Shared Key の有効化では解消しません。詳しくは、[Microsoft の 403 切り分けガイド](https://learn.microsoft.com/en-us/troubleshoot/azure/azure-storage/blobs/authentication/storage-troubleshoot-403-errors)を参照してください。
- `AuthorizationPermissionMismatch` を再試行するのは、`bootstrap` が新しいデータロールを付与した直後だけです。試行は合計で最大 6 回、間隔は 10 秒です。ネットワーク障害やその他の認証エラーは再試行しません。ロールの反映にさらに時間がかかる場合は、アクセスできることを確認してから、`bootstrap` をもう一度実行してください。
- `bootstrap` が失敗すると、作成済みのリソースが残ることがあります。リソースの自動削除や state の移行は行いません。移行に成功した後は、ネットワークエラーを解消するためだけに `migrate` を再実行したり、state を削除したりしないでください。
- 既存アカウントのネットワーク設定は変更しません。組織のポリシーで公開アクセスが無効になっている場合は、管理者が承認したポリシーの変更か、承認済みの閉域アクセス経路が必要です。このコード変更だけでは、公開アクセスが無効になっている既存のアカウントは復旧しません。

### 4.7 リモート state の制限

- state には、Easy Auth で使う Entra アプリケーションのパスワードなどの秘密情報が含まれます。アカウントの Blob を読み取れる人は誰でもこの情報を読めるため、データロールは、環境のプロビジョニングを任せられる運用担当者だけに付与してください。
- キットのリリース鍵（`.azure/<env>/kit-publisher.pem`）は共有されないため、別の経路でコピーします（[4.3 節](#43-別の端末から運用する)）。環境がすでに公開鍵を固定しているのにこのファイルがない場合、`preprovision` は鍵を入れ替えずに停止します。
- 組織の Azure Policy によって、ストレージアカウントが閉域アクセスに制限されることがあります。その場合は、アカウントのプライベートエンドポイントに到達できるネットワークから Terraform を実行してください。
- `azd env refresh` と `azd provision --preview` は、フックを実行せずに Terraform を実行します。このとき使われるのは、最後の `sync` が残した `infra/backend.tf` なので、別の環境のものになっている可能性があります。環境を切り替えた後や新しく作成した後は、先に `./scripts/azd/tfstate.sh sync`（または `preprovision` フック）を実行してください。
- アクセス確認には、Azure CLI のプリンシパルを使います。Terraform が別の資格情報（たとえば `ARM_CLIENT_ID` とクライアントシークレット、またはマネージド ID）を使う場合、CLI で一覧を取得できても、そのプリンシパルに権限があることは確認できません。
- 更新したネットワークの既定値とアクセス確認は、[CLI スタブを使う回帰テスト](../tests/test_tfstate.py)によってローカルで検証しています。実環境では、2026-12-05 に、共有の状態用アカウント（公開アクセスは `Enabled`/`Allow`）とデモ用の単独利用者の設定で `deploy.sh remote` を実行し、参照環境をプロビジョニングしました。このときは、3 節の手順 4 にある 2 回目のプロビジョニングを手動で実行しています。state の Blob には 208 リソースが記録され、すべてのポータルの `/healthz` が `200` を返し、その後の `azd provision --preview` でも変更はありませんでした。この結果から、このアカウントでバックエンドが動作することは確認できましたが、アプリケーションの受け入れの証拠にはなりません。また、Private Endpoint 経由でしか到達できない状態用アカウントでは試していません。これとは別に、読み取りだけの Azure 調査で、ポリシーによって公開アクセスが無効になり、Private Endpoint もなく、Blob の一覧取得が拒否されるアカウントがあることを確認しています。この失敗は、リモートバックエンドのデプロイに成功した証拠にはなりません。

## 5. デプロイ後

### 5.1 ブラウザーでのサインインに必要な管理者の同意（環境ごとに 1 回）

ポータルにサインインするときは、Microsoft Graph の `openid profile email User.Read` を要求します。利用者による同意が制限されているテナントでは、「管理者の承認が必要」と表示され、サインインできません。Azure CLI は事前に承認されているため、`cloud_e2e.py` はこの同意がなくても動作します。

同意はテナントの全利用者に適用されますが、対象はこの環境のアプリ登録（`app-<env>-factory`）だけです。そのため、管理者が環境ごとに 1 回、次の手順で同意を与える必要があります。

1. 「Microsoft Entra ロール」で、クラウドアプリケーション管理者（またはグローバル管理者）を有効化します（[1.1](#11-pim-でロールを有効化する)）。常時割り当てられている場合や、デプロイ時に有効化したロールがまだ有効な場合は、この操作は必要ありません。
2. 次のコマンドで同意を作成します（テナント名は置き換えてください）。最初の 2 行では、ロールをトークンに反映し、サブスクリプションを選び直しています。ロールを有効化した後にサインインしている場合は、この 2 行を省略できます。
3. 作業が終わったら、PIM でロールを非アクティブ化します。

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

ロールがない状態で実行すると、`Authorization_RequestDenied`（Insufficient privileges）で失敗します。コマンドの代わりに、管理センターの「エンタープライズアプリケーション」→対象アプリ→「アクセス許可」→「管理者の同意を与えます」から操作することもできます。同意した後に `AADSTS50105` が表示される場合は、その利用者にアプリロールが割り当てられていないため、`REQUESTER_UPN`／`APPROVER_UPN` を確認してください。

### 5.2 正常性の確認と検証

ポータルの状態は `deploy.sh` がデプロイ時に 1 回確認しています。後から確認し直すときは、次のコマンドを実行します。対象は、選択中の azd 環境です。

```bash
for v in BANK_A_PORTAL_URL BANK_B_PORTAL_URL FED_PORTAL_URL; do
  curl -s -o /dev/null -w "$v %{http_code}\n" "$(azd env get-value "$v")/healthz"
done
```

各ポータルが `200` を返すことを確認してから、`postdeploy` が表示した URL を開きます。ただし、正常な応答が返っても、受け入れが済んだことにはなりません。エンドツーエンドの検証と証拠の収集（`evidence_run.py`、`cloud_e2e.py`、評価・probe・restore の Job）については、[検証計画の 11 章](../docs/validation.ja.md#11-azure環境から証拠を集める)を参照してください。2 回目以降のリリースと、その検査および切り戻し（`release.sh`）は、[運用ガイドの 5 章](../docs/operations.ja.md#5-リリース)で説明しています。

### 5.3 オプトイン機能の追加手順

この節の手順が必要になるのは、[設定ファイル](#21-設定ファイル)で該当する選択肢を有効にした場合だけです。設計と既知の不足は [infra/README.ja.md](./README.ja.md#エージェント実行基盤の選択肢オプトイン) に記載しています。どの手順でも、最後に設定ファイルを編集し、同じ `DEPLOY_DATE` とモードで `deploy.sh` を再実行します。これにより、既存の環境に対して、もう一度プロビジョニングとデプロイが行われます。

- **AI ゲートウェイの閉域化：** APIM の公開アクセスを無効にできるのは、プライベートエンドポイントを作成した後です。そのため、最初に `AI_GATEWAY=apim` でデプロイし、その後、設定ファイルを `AI_GATEWAY=apim-private` に変えて再実行します。

  ```bash
  ./scripts/azd/deploy.sh local --settings .azure/deploy.env
  ```

  リモート state を使う環境では、`local` の代わりに `remote` を指定してください。

- **ホステッドエージェント**（`AGENT_HOST=foundry-hosted`。[hosted-agents](./hosted-agents/azure.yaml) を使い、銀行ごとに 1 つの azd 環境を作成）：メイン環境でイメージをビルドし、エージェント専用の azd 環境からデプロイします。

  ```bash
  az acr build -r "$(azd env get-value AZURE_CONTAINER_REGISTRY_NAME)" -t "factory-hosted:$(git rev-parse --short HEAD)" --target hosted .
  cd infra/hosted-agents && azd env new hosted-bank-a
  azd deploy
  ```

  イメージに含まれるコードは同じですが、ゴールデンカタログは含まれません。`azd deploy` を実行する前に、[azure.yaml](./hosted-agents/azure.yaml) に記載されている値を設定してください。`azd ai agent` 拡張機能も必要です。デプロイが終わったら、リポジトリのルートに戻り、設定ファイルに `HOSTED_AGENT_PRINCIPALS="bank-a:a1:…;bank-a:a2:…;bank-a:a5:…"` を追加して、`deploy.sh` を再実行します。

- **サンドボックス**（`DRILL_HOST=aca-sandbox`）：`--build-arg FACTORY_EXTRAS=sandbox` を付けてイメージをビルドし、サンドボックスの CLI／SDK を使って、そのダイジェストからディスクイメージを作成します。その後、設定ファイルに `SANDBOX_DISK_IMAGE=<id>` を追加して、`deploy.sh` を再実行します。

### 5.4 別の端末から検証だけを続ける

`.azure/<env>/` がない端末でも、デプロイ済みのリソースから必要な値を読み出して azd 環境の値だけを復元すれば、評価 Job の起動、証拠の収集、E2E の実行を続けられます。ただし、Terraform state は復元されません。[リモート state](#43-別の端末から運用する) を使っている環境を除き、この方法で復元した環境では `azd provision`／`azd up` を実行しないでください。

まず、サブスクリプションにデプロイされている azd 環境名の一覧を表示します。次に、作業を続ける環境の名前を `ENV_NAME` に設定し、azd 環境の値を復元します。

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

`DEPLOY_DATE` を export したシェルで、次のコマンドを実行します。新しいシェルを使う場合は、スクリプトが表示した値を export するか、`azd env list` で表示される名前を `ENV_NAME` に設定してください。

```bash
./scripts/azd/deploy.sh down
```

スクリプトは環境を選択した後、次の処理を行います。

1. `azd down --force --purge` を実行します。この処理では、`azd provision` と同じローカルまたはリモートの state を使って `terraform destroy` を実行します（`predown` フックが `sync` を実行します）。
2. [`leftovers.sh check`](#71-azd-provision-で-already-exists-と表示される場合) を実行します。残っているリソースが見つかった場合は一覧を表示し、残りの処理を済ませてからエラーで終了します。一覧を確認したうえで、`./scripts/azd/leftovers.sh purge` を実行してください。
3. リモート state を使っている場合は、この環境の state の Blob を削除します。状態用アカウントが、`deploy.sh` がこの環境の名前で作成した専用のもの（リソースグループ `rg-tfstate-<ENV_NAME>`）であれば、`CanNotDelete` ロックを解除してリソースグループごと削除します。共有の状態用アカウントには、ほかの環境の state も保存されているため、削除しません。
4. `.azure/<env>/`（環境の値とキットのリリース鍵）は残します。この環境がどこからも必要とされなくなったら、`rm -rf ".azure/<env>"` で削除してください。

- azurerm provider は、destroy の際に、論理的に削除された Key Vault と AI Services を完全に消去します（[providers.tf](./providers.tf)）。そのため、同じ名前を再利用できます。論理的に削除された状態で残っているものがあれば、`leftovers.sh check` が報告します。`DEFENDER_FOR_AI=on` の場合、`azd down` を実行すると、Defender for AI は**サブスクリプション全体**で Free に戻ります。
- リソースグループや `.azure/<env>/` だけを削除しないでください。リソースの中には、リソースグループを削除しても残るものがあります。その状態で同じ名前の環境を作成すると、"already exists" で失敗します（[7.1 節](#71-azd-provision-で-already-exists-と表示される場合)）。

## 7. トラブルシューティング

### 7.1 `azd provision` で "already exists" と表示される場合

Azure にあるリソースを環境の state が追跡していないと、Terraform は `a resource with the ID "…" already exists - to be managed via Terraform this resource needs to be imported into the State` と表示して停止します。

リソース名は決定論的に決まります。`local.token` は、サブスクリプション、`AZURE_ENV_NAME`、`AZURE_LOCATION` から導出されるため（`main.tf` を参照）、この 3 つの値が同じ環境を新しく作ると、以前の環境と同じ ID を使うことになります。`deploy.sh` は日付をもとに環境名を付けるので、別の日のデプロイではこの問題を避けられます。同じ日に作り直す場合は、`deploy.sh down` が残っているリソースを確認するほか、別の `ENV_NAME` を使えば衝突を避けられます。これまでに確認した原因は、次の 2 つです。

- **同じ名前の以前の環境から、リソースが残っている。** `azd down` を使わず、リソースグループやローカル state を削除して環境を片付けると発生します。リソースの中には、リソースグループを削除しても消えないものがあるためです。`azurerm_policy_definition.regional_models_only` は、サブスクリプションをスコープとしています。リソースグループの予算（`budget-<env>`）が残ることも確認しました。診断設定（`diag`）も残る場合があります。Microsoft のドキュメントには、同じ名前で作り直したリソースに、削除したリソースの診断設定が引き継がれる場合があると記載されています（[トラブルシューティング記事](https://learn.microsoft.com/en-us/troubleshoot/azure/partner-solutions/diagnostic-settings)）。Activity Log で、診断設定の最後の `write` と、対象リソースが削除および再作成された時刻を比べてください。引き継がれた設定では、再作成後に新しい `write` が記録されないことがあります。ただし、ログの記録がないことだけでは、設定がどのように作られたかを断定できません。
- **Azure では作成が完了したのに、Terraform では失敗として記録された。** たとえば、`pe-ais-<env>` は作成されたものの、Cognitive Services のプライベートエンドポイント接続が `GatewayTimeout` と `IfMatchPreconditionFailed` を返したことがあります。このとき、Terraform にはエンドポイントが記録されず、AI アカウントの `privateEndpointConnections` も空でした。

[leftovers.sh](../scripts/azd/leftovers.sh) を使うと、選択中の環境について、Azure の実際のリソースをローカルまたはリモートの Terraform state と比較し、こうしたリソースを見つけられます。

```bash
# 読み取りのみ。残骸があれば終了コード 1
./scripts/azd/leftovers.sh check
# check が示すものを確認のうえ削除（--yes で確認を省く）
./scripts/azd/leftovers.sh purge
./scripts/azd/leftovers.sh delete-untracked "<エラーに出たリソース ID>"
```

`check` が探すのは、ポリシー定義、予算、論理的に削除された Key Vault・AI Services・API Management、`diag` 診断設定、Entra アプリケーション `app-<env>-factory` です。`purge` がリソースグループを削除することはなく、Entra アプリケーションも、自分が所有者である場合にだけ削除します。

`delete-untracked` は、state が追跡していないことを確認したうえで、環境のリソースグループにあるリソースを 1 つ削除します。診断設定の場合は、Terraform の `<対象 ID>|diag` と、ARM の `<対象 ID>/providers/Microsoft.Insights/diagnosticSettings/diag` のどちらの形式でも指定できます。どちらの形式も state と照合し、削除するのは診断設定だけで、対象のリソースは削除しません。

手動で切り分ける場合は、次の手順で進めます。

1. state に該当するアドレスがないことを確認します。ローカル state の場合は `jq -r '.resources[].type' .azure/<env>/infra/terraform.tfstate` を実行し、リモート state の場合は、環境のバックエンドを使って `terraform state list` を実行します。衝突した ID がいつ誰によって書き込まれたかは、Activity Log で確認してください。
2. 以前の環境から残ったリソースや、作成が途中で止まったリソースは削除します。診断設定には `az monitor diagnostic-settings delete --name diag --resource <対象 ID>`、予算には `az consumption budget delete --budget-name budget-<env> -g rg-<env>` を使います。ポリシー定義は、参照している割り当てがないことを確認してから `az policy definition delete -n <name>` で削除し、プライベートエンドポイントは `az network private-endpoint delete` で削除します。その後 `azd provision` を再実行すると、Terraform が構成をもとに作り直します。
3. 既存のリソースを残す必要があり、内容が構成と一致している場合に限って、削除せずに import します。このときは、その環境で azd が使うものと同じ state、`TF_DATA_DIR`、`main.tfvars.json` を使ってください。

引き継がれた AI の `diag` が `ai.tf` と一致する場合（想定する Log Analytics ワークスペースを使い、`audit` ログと `AllMetrics` が有効になっている場合）は、ログの記録が途切れないように、import を優先してください。**ローカル state** の場合は、対象の環境を選択し、ほかの Terraform 操作が実行されていないことを確認してから、リポジトリのルートで次のコマンドを実行します。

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

対象を絞ったこの plan で、一致している診断設定に変更が出ないことを確認します。ただし、デプロイ全体を検証したことにはなりません。import に成功したら、`azd provision --preview` で全体の計画を確認し、続けて `azd provision` を実行してください。import だけで変わるのは state であり、Azure のリソースは変わりません。

**リモート state** の場合は、[4 節](#4-リモートの-terraform-state-でデプロイする)に従って、選択した環境のバックエンドを初期化します。`terraform state pull` の結果を安全な場所にバックアップしたうえで、上の import と plan のコマンドから `-state` を省いて実行してください。リモート state の環境で、ローカルファイルに対して import を実行してはいけません。

import の際に `ai_users` または `all_identities` について `Invalid for_each argument` が表示される場合は、修正済みの構成に更新してください。修正後の構成では、ロール割り当てのキーを `var.banks` とワーカー分離の設定から導出し、リソースの属性は値にだけ使います。そのため、既存のロール割り当てのアドレスを維持したまま、import の時点でキーが確定します。このエラーを避ける目的で、ロール割り当てを作成したり削除したりしないでください。

この問題を予防するには、環境の削除に `deploy.sh down` を使います（[6 節](#6-削除)）。内部で実行する `azd down` が `terraform destroy` を呼び出し、上に挙げたリソースも削除するためです。リソースグループを直接削除してしまった場合は、残っているリソースを削除してから環境名を再利用するか、別の `DEPLOY_DATE` または `ENV_NAME` を指定して新しい環境をデプロイしてください。state は手で編集しないでください。

### 7.2 その他の既知のエラー

| 症状 | 対処 |
| --- | --- |
| VNet 統合の Container Apps 環境で、`AllowBringYourOwnPublicIpAddress` が未登録と表示される | `az feature register --namespace Microsoft.Network --name AllowBringYourOwnPublicIpAddress`、`az provider register -n Microsoft.Network` の順に実行し、`azd provision` をやり直す |
| `preprovision`：`REQUESTER_UPN, APPROVER_UPN and CAB_MEMBER_UPN must be different people` | [設定ファイル](#21-設定ファイル)で、それぞれ別人の UPN を設定する。デモの場合は `DEMO_SINGLE_USER=on` にする |
| `preprovision`：`LEGACY_EXPERT_UPN must differ from REQUESTER_UPN` | [設定ファイル](#21-設定ファイル)で、申請者とは別の専門家を設定する。デモの場合は `DEMO_SINGLE_USER=on` にする |
| run が `WaitingForHuman`（理由は `CatalogReviewRequired`）のまま進まない | A1 の後の想定どおりの停止。[レガシー専門家](#レガシー専門家のロールlegacyexpert)がカタログのレビューを記録した後、運用者が SimPermit を指定して run を再開する。レビューできる人がいない場合は、`LEGACY_EXPERT_UPN` を設定して再度デプロイする |
| `preprovision`：`kit-publisher.pem is missing but <env> already pins a kit release public key` | 元の端末から鍵をコピーする（[4.3](#43-別の端末から運用する)）。意図的に鍵を入れ替える場合は、`azd env set KIT_PUBLISHER_PUBLIC_KEY_B64 ""` を実行する |
| macOS で `deploy.sh: missing sha256sum` や `base64 does not support -w0` と表示される | `brew install coreutils` を実行する。`PATH` への追加はスクリプトが行う |
| `deploy.sh: sign in first` や `azd is not signed in` と表示される | [1 節](#1-前提条件端末とテナントごとに-1-回)を参照する |
| `deploy.sh: Microsoft Graph rejected the cached Azure CLI token`、または Terraform の `Finding user with UPN` … `401` `InvalidAuthenticationToken: Continuous access evaluation resulted in challenge`（`TokenCreatedWithOutdatedPolicies`） | キャッシュされたトークンが、ロール、PIM、ポリシーの変更より前に発行されている。`az logout && az login` を実行してから、同じコマンドを再実行する。計画の段階で失敗しているため、何も変更されていない |
| `deploy.sh: <env> uses subscription …` | 表示に従って `az account set --subscription <id>` を実行し、再実行する |
| `deploy.sh: <env> uses remote state`／`was provisioned with local state` | 環境がすでに使っている方式で実行するか、[別の方式へ移す](#44-既存の環境をリモート-state-へ移すまたは戻す) |
| `deploy.sh: deployed, but a portal is not healthy` | しばらく待ってから確認し直し（[5.2](#52-正常性の確認と検証)）、その後 Container App のログを調べる |
| 手動実行用のコマンドを貼り付けると、`zsh: command not found: #` と表示されたり、余分な `#` が引数として渡されたりする | `setopt interactivecomments` を実行する |
| `tfstate: cannot list <account>/<container> using Entra ID` | [4.6 節](#46-バックエンドのアクセス確認と-403-の切り分け)を参照する |
| デプロイ後の `azd provision --preview` で、`azurerm_container_app.fed_monitor` に `liveness_probe` を追加する計画が表示される | 2 回目のプロビジョニングを行わない、以前の `deploy.sh` でデプロイした環境（[3 節](#3-ローカルの-terraform-state-でデプロイする)の手順 4 を参照）。`sh ./scripts/azd/preprovision.sh && azd provision --preview` を実行し、変更がこの 1 件だけであることを確認してから `azd provision` を実行する |
| 環境を切り替えた後、`azd provision --preview` が別の環境の state をもとに計画を立てる | `deploy.sh <mode> --preview` を使うか、先に `./scripts/azd/tfstate.sh sync` を実行する（[4.7](#47-リモート-state-の制限)） |
| 初回のデプロイで `creating Scheduled Query Rule` … `api-errors` … `Failed to resolve table or column expression named 'ContainerAppConsoleLogs_CL'` と表示される | このテーブルは、最初のコンソールログが届いた時点で Azure が作成するため、アラートを作成する時点では存在しない。現在の版では、アラート作成時のクエリ検証を省いている。以前の版で発生した場合は、更新してから同じコマンドを再実行する。何も削除する必要はない |
| ブラウザーでサインインすると「管理者の承認が必要」や `AADSTS50105` が表示される | [5.1 節](#51-ブラウザーでのサインインに必要な管理者の同意環境ごとに-1-回)を参照する |
