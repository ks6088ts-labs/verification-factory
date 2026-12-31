# 会社ごとに設定できるCopilot SDKハーネス

[English](./agent-harness.md) | 日本語

自社向けにAIエージェントを設定する人と、VS CodeやCopilot CLIから実行を開始・確認する人に向けて、設定ファイルの構成と使い方を説明します。プロンプト、モデル、ツール、上限はファイルの編集だけで変更でき、Pythonのコードに手を入れる必要はありません。ただし、設定によってエージェントの権限を増やすことはできません。

ハーネスとは、エージェントを動かすための共通コードです。Pythonの呼び出し元、ワーカー、ホステッドエージェント、IDEからの入口のどれを使っても、同じ仕組みで設定を解決し、同じガード付きランナーで実行します（[ADR-I10](./adr/ADR-I10_shared-copilot-sdk-harness.ja.md)）。

| 目的 | 参照先 |
| --- | --- |
| ある設定がどのファイルで決まるかを調べる | [1章](#1-設定の正本) |
| 会社のモデル、上限、ツール、プロンプトを変更する | [2章](#2-pythonを変更せずに会社別の設定を変える) |
| IDEから実行を開始または確認する | [3章](#3-vs-codeまたはcopilot-cliから使う) |
| ランタイムを準備する、またはコンテナやホステッドエージェントをビルドする | [4章](#4-pythonコンテナホステッド環境での実行) |
| 強制される内容と記録される内容を理解する | [5章](#5-強制と再現性) |
| 以前の版からアップグレードする | [6章](#6-破壊的変更と検証) |

2026-12-23の時点で、エージェントは**Microsoft Copilot SDK 2.0.1とランタイム1.0.114**で動いています。2026-12-12には、ワーカーがこの組み合わせを使い、Azureで実際のモデルを呼び出しました（[結果](./evidence/README.ja.md#現行版のazure再検証-2026-12-12)）。一方、IDEからの入口とホステッドエージェントは、ローカルでしかテストしていません。データはすべて架空で、ここに書かれた内容について承認を受けたものはありません。文書全体に共通する状態と限界は、[ドキュメント索引](./README.ja.md#表記と限界)を参照してください。

## 1. 設定の正本

設定を変更するときは、その設定を管理しているファイルを編集します。

| ファイル | 管理する内容 |
| --- | --- |
| [bank-a.json](../.github/harness/profiles/bank-a.json)、[bank-b.json](../.github/harness/profiles/bank-b.json) | 銀行の実行に使う会社別の設定 |
| [federation.json](../.github/harness/profiles/federation.json) | A4による説明を含む連合の設定 |
| [default.json](../.github/harness/profiles/default.json) | 既定のモデル、実行の上限、タイムアウト、再試行、役割ごとの設定 |
| [agents/](../.github/agents/) | ネイティブの`.agent.md`ファイルに書いた役割別の指示と、IDE用の入口となる`factory-run` |
| [skills/](../.github/skills/) | 共通の`SKILL.md`の指示。読み取り専用の資料も任意で追加できる |
| [harness.json](../.github/harness/harness.json) | スキーマとランタイムの版、登録済みの5つの役割、既定のプロファイル、スコープごとに使うプロファイル |
| [mcp.json](../.github/mcp.json) | Copilot CLI向けの`factoryHarness` MCPサーバーの登録（正本）。サーバーは1つのスコープに固定される。VS Code向けには、ルートの[.mcp.json](../.mcp.json)に同じ登録がある |

ハーネスは最初に既定のプロファイルを読み込み、続いて会社のプロファイルを1つ重ねます。このとき、オブジェクトはマージし、リストは丸ごと置き換えます。モデルを変更する場合は、デプロイ側の許可リストに含まれるものを指定する必要があり、指定したモデルは実行のスナップショットに保存されます。

未知のフィールド、`null`による上書き、未登録のツールや役割、キーの重複、ファイルの欠落、設定ルートの外を指すパスは、いずれもエラーになります。

役割、ツールのコード、オラクルの規則、承認、本番向けの機能は、設定では追加できません。銀行の実行で使うのはA1、A2、A3、A5で、A4は連合の監視の中で動きます。

### 実行を正しく比較する

実行ごとに、モデル名だけでなく、モードと解決後のプロファイルも記録してください。

- `baseline`の実行ではモデルを使いませんが、要求が拒否されることの確認には使えます。
- `hybrid`のトレースを見るときは、最初に行う固定の一括検査と、その後にモデルが選んだプローブを区別します。モデル自身の選択を表しているのは、後者だけです。
- トレースやIDEでの会話は、[レビュー済みのパッケージとウェーブの判断](./design.ja.md)の代わりにはなりません。

## 2. Pythonを変更せずに会社別の設定を変える

1. `bank-b.json`など、対象の会社のプロファイルを編集します。
2. ツールを変更した場合は、役割の指示もそれに合わせて更新します。ハーネスが自動で書き換えることはありません。
3. 設定を検証し、解決後の内容を確認します。

```bash
make install-deps-dev harness-runtime schemas
uv run --frozen factory harness validate --scope bank-b
uv run --frozen factory harness inspect --scope bank-b
make harness-check
```

`validate`と`inspect`はモデルを呼び出しません。`harness-check`では、**決められた応答を返すプロバイダー**に対して、実際のSDKとランタイムを動かします。編集した内容が反映されるのは、新しく開始した実行だけです。

次の例では、承認済みのモデルを選び、予算と任意の訓練の回数を減らし、A1が使えるツールを制限しています。

```json
{
  "profile_id": "bank-b",
  "model": "gpt-4o",
  "limits": {"max_llm_calls": 20, "max_tokens": 60000},
  "agents": {
    "a1-understanding": {
      "tools": ["get_static_graph", "read_asset", "submit_catalog"],
      "skills": ["factory-gateway-understanding"]
    },
    "a3-resilience-drill": {"max_optional_drills": 2}
  }
}
```

### プロファイルのフィールド

| 階層 | フィールド |
| --- | --- |
| プロファイル | `profile_id`、`model`、`limits`、`reasoning_effort`、`llm_timeout_s`、`llm_max_retries`、`deadline_s`、`max_optional_drills`、`agents` |
| 個別の役割に追加できるフィールド | `definition`、`tools`、`skills` |

`definition`には、差し替え用の`.agent.md`ファイルを`.github/`からの相対パスで指定します。役割の名前は変更できません。

`reasoning_effort`には、`low`、`medium`（既定）、`high`、`xhigh`のいずれかを指定します。送信するのは、[レジストリ](../src/factory/governance.py)に推論モデルとして登録されているモデルだけです。`in-country`モードではTerraformが`FACTORY_DEFAULT_MODEL`を設定し、すべてのプロファイルのモデルをその値に置き換えます。

### プロンプトと知識

文言を変えるときは`.agent.md`または`SKILL.md`を編集し、知識を追加するときは名前付きのスキルとして登録します。スキルの`references/`または`assets/`ディレクトリに置いた読み取り専用の`.md`、`.txt`、`.json`ファイルは、サイズに上限のあるコンテキストとしてエージェントに渡されます。

スキルからファイルシステムを読み取ったり、スクリプトを実行したり、実行可能なコードをインポートしたり、リモートのコードを読み込んだりすることはできません。サイズの上限は、1ファイルが128,000バイト、1バンドルが1,000,000バイトです。

## 3. VS CodeまたはCopilot CLIから使う

### ローカルのポータルで実行を開始する

1. 2章の手順で依存関係とランタイムを準備してから、`uv run --frozen factory dev`で合成データのポータルを起動します。
2. MCPホストの環境変数を設定します。

   ```bash
   export BANK_ID=bank-a
   export FACTORY_API_URL=http://127.0.0.1:8000/bank-a
   export FACTORY_MCP_DEV_USER=alice
   ```

3. 使用するクライアントでリポジトリを開き、ワークスペースの信頼とMCPに関する確認を承認します。Copilot CLIは`.github/mcp.json`を、VS Codeは[.mcp.json](../.mcp.json)を読み込みます。後者には、[Azureの参照用サーバー](../CONTRIBUTING.ja.md#vs-codeからazure実装の参考情報を調べる)も登録されています。これらのファイルがあるだけでは、権限は一切付与されません。
4. **factory-run**エージェントを選び、ハーネスの検証、明示的に依頼する実行の開始、IDが分かっている実行や証拠の確認のいずれかを依頼します。

### A1の後に続行する

銀行の実行は、`baseline`も含めてすべて、A1が終わると`WaitingForHuman/CatalogReviewRequired`で停止します。先へ進むには、`Bank.<bank>.LegacyExpert`のロールを持つ人（ローカルでは`expert`ユーザー）が、`Approved`または`Returned`を記録しなければなりません。この記録はMCP経由では行えず、テストでも人が使う別のサービスを呼び出しています。

再開には、承認済みのレビューと、有効なSimPermit（人が発行する訓練の許可証）が必要です。条件がそろうと、ワーカーがキットの署名とダイジェスト、ソース、プロファイル、レビューを検証し直し、`KIT.json`が変更されていればA2の手前で拒否します。ソースやプロファイルが変わっている場合は、新しい実行を開始してください。専門家による訂正がオラクルの期待値を変えることは決してありません。

### 別の銀行、ポータル、ワークスペースに接続する

| 接続先 | 変更する内容 |
| --- | --- |
| Bank-B | `BANK_ID`とURLを変更する |
| Azure上のリモートポータル | `FACTORY_MCP_DEV_USER`の設定を解除する。`FACTORY_API_URL`にHTTPSのアドレスを指定し、`FACTORY_API_SCOPE`にも`api://<application-client-id>/.default`などの値を設定する |
| 別のワークスペース | `uv run --frozen factory harness export-mcp --out <workspace>/.mcp.json`を実行する。既存のファイルは決して上書きしないため、すでにある場合は手作業でマージする |

リモートポータルに接続するには、Azure Identityの資格情報にAPIのロールが割り当てられている必要があります。トークンは保存されず、開発用のサインインは拒否されます。登録ファイルでは、`${NAME:-default}`の形式で既定値を指定できます。

### MCPツールでできることとできないこと

用意しているツールは`validate_harness`、`start_run`、`get_run`、`get_evidence`の4つです。許可証の発行、レビュー、再開、証拠の受理や再提出、完了処理（closure）、署名、承認、コマンドの実行には対応していません。

ロールの検査はAPIが行います。MCPブリッジは銀行を確認したうえで、想定する設定バンドルのダイジェストを送信し、設定が異なるサーバーは拒否します。また、冪等キーは再利用します。

**正式な実行は、共通のSDKランナーの中だけで行います。** IDEでのチャットは下書きにすぎず、判定、証拠への署名、人による受理として扱われることは決してありません。

### 確認できていないこと

Copilot CLIが登録ファイルの`type: stdio`や`type: local`を受け付けるかどうかは、**未確認**です。信頼していないチェックアウトでは、この検査がスキップされたためです。確認だけを目的に信頼を付与したり、推測で登録を書き換えたりしないでください。

2つの`factoryHarness`エントリが同一に保たれていることは、テストで確認しています。ただし、エクスポートとブリッジの検査に合格しても、クライアントがサーバーを検出できることの証明にはなりません。

## 4. Python、コンテナ、ホステッド環境での実行

### よく行う作業

- ランタイムの準備：`make harness-runtime`を実行すると、ランタイムを事前にダウンロードし、チェックサムを検証します。起動時にダウンロードが発生することはありません。用意済みのバイナリを使う場合は`FACTORY_COPILOT_CLI`に指定しますが、版は同じでなければなりません。
- レビュー済みの別の設定の使用：設定のルートを`FACTORY_HARNESS_DIR`に指定します。ディレクトリが存在しなければエラーになります。指定しない場合、チェックアウトからの実行では`.github/`を、インストール済みのwheelではパッケージに含まれる同じ資産を読み込みます。現在のディレクトリや個人のCopilot設定が使われることは決してありません。
- Pythonからの呼び出し：実行サービスまたはオーケストレーターを使います。共通コードは[harness/](../src/factory/harness/)にあり、型付きツールと検証処理は各ドメインのモジュールに置いています。
- エージェントの実行場所の選択：`AGENT_HOST`を設定します。

| `AGENT_HOST` | エージェントの実行場所 |
| --- | --- |
| `inprocess` | ワーカーが実行を受け持ち、ランタイムは管理対象の子プロセスとして動く |
| `foundry-hosted`（オプトイン） | A1、A2、A5がホステッドエージェントとして動く。A3は許可証を検査するワーカー側に、A4は連合の監視に残る |

### イメージに含まれるもの

アプリのイメージとホステッドエージェントのイメージには、設定とランタイムを含めます。期待値を収めたゴールデンカタログは、どちらにも決して含めません。wheelには、署名済みのキット、合成の資産、オラクルのデータのいずれも入っていません。

### 分離とモデルへの接続

SDK v2は既定でプロセス内（in-process）で動きますが、ハーネスでは`RuntimeConnection.for_spawned_stdio`を明示的に選んでいます。こうすることでクラッシュの影響を隔離でき、実行ごとに専用のHOME、環境変数、作業ディレクトリを割り当てられます。この選択を`COPILOT_SDK_DEFAULT_CONNECTION`で上書きすることはできません。

推論には、既存のAzureエンドポイント、承認済みのデプロイ、マネージドIDを使い、開発者個人のCopilotサブスクリプションは決して使いません。GPT-6系で推論とツールを併用できるのはResponses APIだけなので、モデルの呼び出しにはAzure OpenAIのResponses APIを`store=false`で使います。サービス側に会話は保存しません。暗号化された推論項目は、エージェントの実行1回の間だけメモリに置き、対応するツール呼び出しと一緒に送り返します。ハーネスを導入しても、Azureのサービスやデプロイは増えません。

## 5. 強制と再現性

### 1回の実行に対する上限

| 対象 | 既定の上限 |
| --- | --- |
| 銀行の実行1回 | 計画5回、モデル呼び出し30回、200,000トークン |
| A4 | 呼び出し2回、8,000トークン、20秒 |

役割ごとに上限を設定しても、使用済みの予算が戻ることは決してありません。1回の応答でトークンの上限を超えることはあり得ますが、その場合は応答に含まれるツールの実行と、それ以降の呼び出しをすべて止めます。使用量が分からないときは、残りの枠をすべて予約済みとして扱います。ホステッドエージェントからの応答が失われた場合も、予約はそのまま残ります。なお、予約した量は、請求される使用量とは異なります。

### エージェントがアクセスできる範囲

SDKはempty modeで起動し、使えるツールとスキルを明示的に列挙します。環境に登録されたMCPサーバーや既存のGitHubサインインは引き継がれず、シェルやネットワークのツールも使えません。許可の確認を省略できるのは、コードで結び付けた型付きツールだけで、その場合も憲章、プロファイル、スコープ、予算、ポリシーの検査は通過する必要があります。それ以外の要求はすべて拒否します。

推論用の名前付き接続はホストが1つだけ管理し、モデルも明示的に定義します。要求に指定するモデル名には、設定したデプロイの名前を使います。CAPIは無効にしているため、BYOK（自前の鍵を使う設定）を通じて、開発者のサブスクリプションによる推論が有効になることはありません。

### モデル呼び出しごとの検査

モデルの呼び出しは、すべて`CopilotRequestHandler`が同期的に制御します。処理の順序は、ポリシーの検査、呼び出し枠の永続的な予約、上限付きのAzure要求の送信、使用量の検証、出力ポリシーの適用、結果の引き渡しです。非同期で届く使用量イベントとAI Creditsのソフト上限は、予算の判断に使いません。

### 実行ごとに記録される内容

実行ごとに、解決後の設定と完全なSHA-256を、銀行専用の非公開SQLに保存します。スナップショットの対象は、プロンプト、スキル、ポリシー、モデル、上限、ランタイムのID、ツール契約のフィンガープリントで、再開した実行もこのスナップショットを使います。`prompt_version`は表示専用です。API、トレース、レジストリのエクスポート、マニフェストにもこの来歴を載せますが、プロンプトの本文は含めません。

### 結果の再検証

- ホステッドエージェント（契約v2）：実行、銀行、役割、バンドル、ポリシー、ツール、使用量、出力の形式を検査します。これに加えて、ワーカーがA1の引用を検証し、A2の結果を自身のオラクルで再実行し、A5の参照と数値を照合します。
- A5の文章：自動で検証済みになることは決してありません。`Unverified`のまま残り、結果と食い違う合格を主張していれば`Contradicted`が付きます。内容のレビューは人が行います。
- 証拠パッケージ：別の検査で、成果物がすべてそろっていること、IDに重複がないこと、版とスコープが正しいこと、登録済みのバイト列と一致することを確認します。
- 失敗：AIの処理が明示的に失敗した場合や予算を使い切った場合、結果はIncompleteになります。

## 6. 破壊的変更と検証

### 既存の環境をアップグレードする

1. `make install-deps-dev harness-runtime`を実行します。以前のパッケージが削除され、`microsoft-copilot-sdk==2.0.1`のインストールとランタイム1.0.114の準備が行われます。`import copilot`の書き方は変わりません。新旧のパッケージは名前空間`copilot`を共有するため、決して同時にインストールしないでください。
2. 以前の設定`AOAI_DEPLOYMENT`、`BUDGET_MAX_PLANS`、`BUDGET_MAX_LLM_CALLS`、`BUDGET_MAX_TOKENS`、`LLM_TIMEOUT_S`、`LLM_MAX_RETRIES`をプロファイルに移します。1つでも値が残っていると検証に失敗します。`AOAI_ENDPOINT`と`AOAI_DEPLOYMENTS`は、引き続きデプロイ時に指定します。`AOAI_API_VERSION`は使わなくなりました。
3. ワーカーのイメージとホステッドエージェントのイメージを同時に更新します。`factory.hosted/v2`と、固定したSDKおよびランタイムの版が両者で一致していなければなりません。バンドルが一致しない場合は動作しません。
4. 新しい実行を開始します。以前のSDKで作られたスナップショットや、信頼できるスナップショットのない過去の実行は再開できません。署名済みの証拠を書き換えたり、現在の設定を過去の実行のものとして扱ったりすることは、決してしないでください。

モデルのエンドポイントがない場合は、ローカルのポータルと同じく`baseline`を選びます。スキーマの初期化では、スナップショットとそのダイジェストを保存するために、NULLを許容する列が追加されます。

v1用のアダプターは用意しておらず、別のトランスポートへのフォールバックもありません。Agent Frameworkは削除しました。オフラインテストでは、決められた応答を返すプロバイダーを使って、実際のSDKのループを動かします。

### 変更を検証する

`make ci-test`、`make ci-lint`、`make docker-build`を実行し、Terraformを変更した場合は`make iac`も実行します。

Pythonのゲートでは、ビルドしたwheelをチェックアウトの外にインストールする確認も行います。個別のテストでは、会社の設定だけを変えた場合の動作、実際のSDKによるツール呼び出し、予算とキャンセル、ポリシー、スナップショット、MCPの認可、ホステッドエージェントの結果の再検証を扱います。

品質、遅延、費用に関する以前の結果は、この版には当てはまりません。実際のAzureの呼び出し、ほかのOSでの動作、請求との照合、モデル選定に関するUS-21のゲートについては、それぞれ専用の証拠が必要です。

## 出典

- [SDK 2.0.1のリリース](https://github.com/microsoft/copilot-sdk/releases/tag/v2.0.1)、[Pythonパッケージ](https://pypi.org/project/microsoft-copilot-sdk/2.0.1/)
- [SDK v2移行ガイド](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/v2-breaking-changes.md)、[in-process hostingのトレードオフ](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/setup/in-process-runtime.md)
- [Copilotカスタムエージェントの作成とSDKでの読み込み](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/custom-agents)
- [共通カスタマイズの配置場所](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/customization-locations)
- [SDKのempty modeと分離](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/multi-tenancy)
- [スキル](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/skills)、[使用量](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/usage-and-billing)、[セッションの上限](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/session-limits)
- [ランタイムの準備](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/bundled-cli)、[AzureでのBYOK](https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/byok)
- [VS Codeでのエージェントの互換性](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference)、[MCPの設定](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
