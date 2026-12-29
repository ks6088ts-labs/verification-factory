# 会社別に設定できる Copilot SDK ハーネス

[English](./agent-harness.md) | 日本語

このガイドは、自社向けにAIエージェントを設定する人と、VS CodeやCopilot CLIから実行を始めたり確認したりする人のためのものである。プロンプト、モデル、ツール、上限は、Pythonを変えずに、ファイルの編集だけで変えられる。設定によって、エージェントの権限を増やすことはできない。

ハーネスとは、エージェントを動かす共通のコードである。Pythonの呼び出し元、ワーカー、ホステッドエージェント、IDEの入口は、すべて同じ設定の解決処理と、同じガード付きのランナーを使う（[ADR-I10](./adr/ADR-I10_shared-copilot-sdk-harness.ja.md)）。

| 目的 | 読む章 |
| --- | --- |
| ある設定を決めるファイルを探す | [1章](#1-設定の正本) |
| 会社のモデル、上限、ツール、プロンプトを変える | [2章](#2-python-を変更せず会社別に調整する) |
| IDEから実行を始める、確認する | [3章](#3-vs-code-または-copilot-cli-から使う) |
| ランタイムを準備する、コンテナやホステッドエージェントを作る | [4章](#4-pythonコンテナホステッド実行) |
| 何を強制し、何を記録するかを知る | [5章](#5-強制と再現性) |
| 以前の版から更新する | [6章](#6-破壊的変更と検証) |

**状況（2026-12-23）。** エージェントは**Microsoft Copilot SDK 2.0.1とruntime 1.0.114**で動く。ワーカーは2026-12-12に、これを使ってAzureで実際のモデルを呼び出した（[結果](./evidence/README.ja.md#現行版のazure再検証-2026-12-12)）。IDEの入口とホステッドエージェントは、ローカルでしか試験していない。データはすべて架空で、承認を受けたものはない。共通の状態と限界は[ドキュメント索引](./README.ja.md#表記と限界)にある。

## 1. 設定の正本

設定を変えるには、それを持つファイルを編集する。

| ファイル | 決める内容 |
| --- | --- |
| [bank-a.json](../.github/harness/profiles/bank-a.json)、[bank-b.json](../.github/harness/profiles/bank-b.json) | 銀行の実行に使う、会社ごとの設定 |
| [federation.json](../.github/harness/profiles/federation.json) | A4の説明を含む、連合の設定 |
| [default.json](../.github/harness/profiles/default.json) | 既定のモデル、実行の上限、タイムアウト、再試行、役割ごとの設定 |
| [agents/](../.github/agents/) | ネイティブの`.agent.md`形式で書いた役割の指示と、IDEの入口`factory-run` |
| [skills/](../.github/skills/) | 共通の`SKILL.md`の指示。読み取り専用の資料も置ける |
| [harness.json](../.github/harness/harness.json) | スキーマとruntimeの版、登録済みの5つの役割、既定のプロファイル、範囲ごとに使うプロファイル |
| [mcp.json](../.github/mcp.json) | Copilot CLI向けの、`factoryHarness` MCPサーバーの登録の正本。サーバーは1つの範囲に結び付く。ルートの[.mcp.json](../.mcp.json)は、VS Code向けに同じ登録を持つ |

**設定の組み合わせ方。** ハーネスは、まず既定のプロファイルを読み、次に会社のプロファイルを1つ読む。オブジェクトは統合し、リストは置き換える。変更後のモデルは、配置先の許可リストになければならない。モデルの指定は、実行のスナップショットに残る。

**拒否するもの。** 未知のフィールド、`null`による上書き、登録のないツールや役割、キーの重複、ファイルの欠落、設定のルートの外のパスは、エラーになる。

**設定ではできないこと。** 役割、ツールのコード、オラクルの規則、承認、本番の機能は追加できない。銀行の実行はA1、A2、A3、A5を使う。A4は連合の監視の中で動く。

### 実行を正しく比べる

実行ごとに、モデルの名前だけでなく、モードと、実際に適用されたプロファイルを記録する。

- `baseline`の実行は、モデルを使わない。それでも、要求が拒否されることは示せる。
- `hybrid`のトレースでは、固定の一巡と、その後にモデルが選んだプローブを分ける。モデルによる選択を示すのは、後者だけである。
- トレースもIDEの会話も、[確認済みのパッケージとウェーブの判断](./design.ja.md)の代わりにはならない。

## 2. Python を変更せず会社別に調整する

1. 会社のプロファイル（例：`bank-b.json`）を編集する。
2. ツールを変えた場合は、役割の指示をそれに合わせて直す。ハーネスは自動では直さない。
3. 設定を検証し、実際に適用される内容を確認する。

```bash
make install-deps-dev harness-runtime schemas
uv run --frozen factory harness validate --scope bank-b
uv run --frozen factory harness inspect --scope bank-b
make harness-check
```

`validate`と`inspect`はモデルを呼ばない。`harness-check`は、**台本化したprovider**に対して、実際のSDKとruntimeを動かす。編集は、新しい実行だけに効く。

次の例は、承認済みのモデルを選び、予算と任意の訓練の数を減らし、A1のツールを制限する。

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

| 範囲 | フィールド |
| --- | --- |
| プロファイル | `profile_id`、`model`、`limits`、`llm_timeout_s`、`llm_max_retries`、`deadline_s`、`max_optional_drills`、`agents` |
| 1つの役割だけに追加できるもの | `definition`、`tools`、`skills` |

`definition`には、代わりに使う`.agent.md`ファイルを指定する。パスは`.github/`からの相対とし、役割の名前は変えない。

### プロンプトと知識

文言は`.agent.md`か`SKILL.md`で変える。知識は、名前を付けたスキルとして追加する。スキルの`references/`または`assets/`に置いた読み取り専用の`.md`、`.txt`、`.json`は、大きさに上限のあるコンテキストとして、エージェントに渡る。

スキルは、ファイルシステムの読み取り、スクリプトの実行、実行可能なコードのimport、リモートのコードの読み込みができない。上限は、1ファイルが128,000バイト、1つのbundleが1,000,000バイトである。

## 3. VS Code または Copilot CLI から使う

### ローカルのポータルで実行を始める

1. 2章のとおりに依存関係とruntimeを準備し、合成データのポータルを起動する：`uv run --frozen factory dev`。
2. MCPホストの環境を設定する。

   ```bash
   export BANK_ID=bank-a
   export FACTORY_API_URL=http://127.0.0.1:8000/bank-a
   export FACTORY_MCP_DEV_USER=alice
   ```

3. クライアントでリポジトリを開き、ワークスペースの信頼とMCPの確認を承認する。Copilot CLIは`.github/mcp.json`を読む。VS Codeは[.mcp.json](../.mcp.json)を読む。こちらには[Azureの参考情報サーバー](../CONTRIBUTING.ja.md#vs-code-で-azure-実装の参考情報を参照する)も含まれる。ファイル自体は、何の権限も与えない。
4. **factory-run**エージェントを選ぶ。ハーネスの検証、明示的に依頼する実行の開始、IDの分かっている実行や証拠の確認を頼む。

### A1の後で続ける

`baseline`を含むすべての銀行の実行は、A1の後に`WaitingForHuman/CatalogReviewRequired`で止まる。`Bank.<bank>.LegacyExpert`のロールを持つ人（ローカルでは`expert`）が、`Approved`または`Returned`を記録しなければならない。MCPからは記録できない。試験でも、人向けの別のサービスを使う。

再開するには、承認済みのレビューと、有効なSimPermit（人が発行する訓練の許可証）が必要である。そのうえで、ワーカーがキットの署名とダイジェスト、出典、プロファイル、レビューを確かめ直す。`KIT.json`が変わっていれば、A2の前に拒否する。出典やプロファイルを変えた場合は、新しい実行を始める。専門家の訂正が、オラクルの期待値を変えることは決してない。

### 別の銀行、ポータル、ワークスペースにつなぐ

| 接続先 | 変えるもの |
| --- | --- |
| Bank-B | `BANK_ID`とURLを変える |
| Azure上のリモートのポータル | `FACTORY_MCP_DEV_USER`を解除する。`FACTORY_API_URL`にHTTPSのアドレスを、`FACTORY_API_SCOPE`に`api://<application-client-id>/.default`などを設定する |
| 別のワークスペース | `uv run --frozen factory harness export-mcp --out <workspace>/.mcp.json`を実行する。既存のファイルは上書きしないので、すでにある場合は手で統合する |

リモートのポータルでは、Azure Identityの資格情報にAPIのロールが必要である。トークンは保存せず、開発用のサインインは拒否する。登録には、`${NAME:-default}`の形で既定値を書ける。

### MCPのツールでできること、できないこと

ツールは`validate_harness`、`start_run`、`get_run`、`get_evidence`の4つである。許可証の発行、レビュー、再開、証拠の受理や再提出、完了（closure）、署名、承認、コマンドの実行はできない。

ロールはAPIが確かめる。MCPのブリッジは、銀行を確かめ、期待する設定のbundleのダイジェストを送る。設定の異なるサーバーは拒否し、冪等キーは再利用する。

**正式な実行は、共通のSDKランナーだけで行う。** IDEの会話は下書きである。判定、証拠の署名、人の受理には決してならない。

### まだ確認していないこと

Copilot CLIが、登録の`type: stdio`と`type: local`のどちらを受け付けるかは**未確認**である。信頼していないcheckoutだったため、検査を省略した。これを試すためだけに信頼を与えたり、推測で登録を書き換えたりしない。2つの`factoryHarness`の登録が同一であることは、試験で確かめている。エクスポートとブリッジの検査は、クライアントがサーバーを見つけることを証明しない。

## 4. Python・コンテナ・ホステッド実行

### よく行う作業

- **runtimeを準備する。** `make harness-runtime`を実行する。runtimeを事前にダウンロードし、checksumを検証する。起動時には何もダウンロードしない。準備済みのバイナリを使うには、`FACTORY_COPILOT_CLI`を設定する。同じ版でなければならない。
- **確認済みの別の設定を使う。** そのルートを`FACTORY_HARNESS_DIR`に設定する。ディレクトリがなければエラーになる。設定しない場合、checkoutは`.github/`を、インストールしたwheelはパッケージに含まれる同じ資産を読む。現在のディレクトリや個人のCopilotの設定は、決して適用しない。
- **Pythonから呼び出す。** 実行のサービスかオーケストレーターを使う。共通のコードは[harness/](../src/factory/harness/)にある。型付きのツールと検証は、各分野のモジュールに残している。
- **エージェントを動かす場所を選ぶ。** `AGENT_HOST`を設定する。

| `AGENT_HOST` | エージェントを動かす場所 |
| --- | --- |
| `inprocess` | ワーカーが実行を受け持ち、runtimeは管理された子プロセスになる |
| `foundry-hosted`（オプトイン） | A1、A2、A5がホステッドエージェントとして動く。A3は、許可証を検査するワーカーに残る。A4は連合の監視に残る |

### イメージに含まれるもの

アプリのイメージとホステッドのイメージには、設定とruntimeが入る。正解を持つゴールデンカタログは、決して含まない。wheelには、署名済みのキット、合成の資産、オラクルのデータは入らない。

### 分離とモデルへの接続

SDK v2の既定はプロセス内（in-process）の実行だが、ハーネスは`RuntimeConnection.for_spawned_stdio`を明示的に選ぶ。そのため、クラッシュの影響を切り離せる。HOME、環境変数、作業ディレクトリも、実行ごとに専用となる。`COPILOT_SDK_DEFAULT_CONNECTION`では、この選択を上書きできない。

推論には、既存のAzureのエンドポイント、APIの版、承認済みの配置、マネージドIDを使う。開発者のCopilotの契約は決して使わない。ハーネスによって増えるAzureのサービスや配置はない。

## 5. 強制と再現性

### 1回の実行の上限

| 範囲 | 既定の上限 |
| --- | --- |
| 銀行の実行1回 | 計画5回、モデル呼び出し30回、100,000トークン |
| A4 | 呼び出し2回、8,000トークン、20秒 |

役割ごとの上限を設けても、使った予算は決して戻らない。応答1回分は、トークンの上限を超えることがある。その場合は、その応答のツールと、以後の呼び出しをすべて止める。使用量が分からなければ、残りの枠をすべて予約する。ホステッドエージェントの応答が失われたときも、予約は残る。予約は、請求される使用量ではない。

### エージェントが使えるもの

SDKはempty modeで動かし、ツールとスキルを明示する。環境にあるMCPサーバー、引き継いだGitHubのサインイン、シェルやネットワークのツールはない。許可の確認を省けるのは、コードに結び付けた型付きのツールだけである。それも、チャーター、プロファイル、範囲、予算、ポリシーの検査に通らなければならない。ほかの要求はすべて拒否する。

ホストは、名前を付けた推論の接続を1つだけ持ち、モデルの定義を明示する。要求に書くモデル名には、設定した配置をそのまま使う。CAPIは無効なので、BYOK（自前の鍵を使う設定）によって、開発者の契約での推論が有効になることはない。

### モデルの呼び出しごとの検査

`CopilotRequestHandler`が、すべてのモデルの呼び出しを同期的に制御する。順序は、ポリシーの検査、呼び出し枠の永続的な予約、上限付きのAzureへの要求、使用量の確認、出力のポリシーの適用、結果の引き渡しである。非同期の使用量イベントと、AI Creditsのソフト上限は、予算の判断に使わない。

### 実行が記録するもの

実行ごとに、実際に適用した設定と完全なSHA-256を、銀行の非公開のSQLに保存する。スナップショットには、プロンプト、スキル、ポリシー、モデル、上限、runtimeのID、ツールの契約のフィンガープリントを含む。再開した実行は、このスナップショットを使う。`prompt_version`は表示専用である。API、トレース、レジストリのエクスポート、マニフェストは、プロンプトの本文を含まずに、この来歴を持つ。

### 結果を検証し直す方法

- **ホステッドエージェント（契約v2）。** 実行、銀行、役割、bundle、ポリシー、ツール、使用量、出力の形を照合する。ワーカーは、それとは別に、A1の引用を検証し、A2を自身のオラクルで再実行し、A5の参照と数値を確かめる。
- **A5の文章。** 自動で検証済みになることはない。`Unverified`のままとなる。結果が否定する合格を主張した場合は、`Contradicted`になる。内容は人が確認する。
- **証拠パッケージ。** 別の検査で、成果物がそろっていること、IDが一意であること、版と範囲が正しいこと、登録済みのバイト列と一致することを確かめる。
- **失敗。** AIが明示的に失敗するか、予算を使い切ると、結果はIncompleteになる。

## 6. 破壊的変更と検証

### 既存の環境を更新する

1. `make install-deps-dev harness-runtime`を実行する。古い配布を削除し、`microsoft-copilot-sdk==2.0.1`を入れ、runtime 1.0.114を準備する。`import copilot`は変わらない。2つの配布は`copilot`という名前空間を共有するため、決して同時に入れない。
2. 以前の設定`AOAI_DEPLOYMENT`、`BUDGET_MAX_PLANS`、`BUDGET_MAX_LLM_CALLS`、`BUDGET_MAX_TOKENS`、`LLM_TIMEOUT_S`、`LLM_MAX_RETRIES`をプロファイルへ移す。どれかに値が残っていると、検証はエラーになる。`AOAI_ENDPOINT`、`AOAI_DEPLOYMENTS`、`AOAI_API_VERSION`は、引き続き配置時の入力である。
3. ワーカーとホステッドのイメージを同時に更新する。`factory.hosted/v2`と、固定したSDKとruntimeの版が一致しなければならない。bundleが合わなければ動かない。
4. 新しい実行を始める。古いSDKのスナップショットと、信頼できるスナップショットのない古い実行は、再開できない。署名済みの証拠を書き換えたり、現在の設定を古い実行のものとして扱ったりすることは、決してしない。

モデルのエンドポイントがなければ、`baseline`を選ぶ。ローカルのポータルもそうする。スキーマの初期化では、スナップショットとそのダイジェストのために、NULLを許す列を追加する。

v1のアダプターはなく、別の通信方式へのフォールバックもない。Agent Frameworkは削除した。オフラインの試験は、台本化したproviderを使い、実際のSDKのループを動かす。

### 変更を検証する

`make ci-test`、`make ci-lint`、`make docker-build`を実行する。Terraformを変えた場合は、`make iac`も実行する。

Pythonの検査では、ビルドしたwheelをcheckoutの外にもインストールする。個別の試験は、会社の設定だけの変更、実際のSDKでのツールの呼び出し、予算と中断、ポリシー、スナップショット、MCPの認可、ホステッドの結果の再検証を対象とする。

品質、遅延、費用の以前の結果は、この版には当てはまらない。Azureでの実際の呼び出し、ほかのOS、請求との照合、モデル選定のUS-21のゲートには、それぞれ別の証拠が要る。

## 出典

- [SDK 2.0.1 リリース](https://github.com/microsoft/copilot-sdk/releases/tag/v2.0.1)、[Python 配布](https://pypi.org/project/microsoft-copilot-sdk/2.0.1/)
- [SDK v2 移行ガイド](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/v2-breaking-changes.md)、[in-process hosting のトレードオフ](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/setup/in-process-runtime.md)
- [Copilot custom agents と SDK 読込](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/custom-agents)
- [共用する設定の配置場所](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/customization-locations)
- [SDK empty mode と分離](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/multi-tenancy)
- [Skills](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/skills)、[usage](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/usage-and-billing)、[session limits](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/session-limits)
- [Runtime の準備](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/bundled-cli)、[Azure BYOK](https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/byok)
- [VS Code Agent の互換性](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference)、[MCP 設定](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
