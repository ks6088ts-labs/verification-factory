# コントリビューションガイド

[English](./CONTRIBUTING.md) | 日本語

## 変更の進め方

1. **要件を示す。** [PRD](docs/prd.ja.md)の該当するユーザーストーリーまたは要件にリンクします。新しい要件の場合は、先に受入条件と合格基準を書きます。
2. **判断を記録する。** 設計が変わる場合は、[ADR](docs/adr/README.ja.md)に記録します。
3. **実装する。** AIを使っても構いませんが、入力できるのは合成データか機密でない資料に限ります。出来上がったものには、自分で責任を持ってください。
4. **検査する。** [CIと同じコマンド](#pull-requestを出す前に)で確認します。不合格になったときは、コードか設計を直してください。合格基準を下げてはいけません。
5. **測定する。** 動作について何かを主張する場合は、測定して裏付けます。失敗した結果も削除せずに残します。

この資産を別の場所で再利用した場合は、その経験を知らせることも貢献になります。知らせてほしい内容は、[再利用ガイド](./docs/reuse.ja.md#10-分かったことを共有する)に記載しています。

## 開発環境

Python 3.13、[uv](https://docs.astral.sh/uv/)、GNU Make、Terraform、[tflint](https://github.com/terraform-linters/tflint)が必要です。イメージ、Dockerfile、セキュリティのスキャンも行う場合は、Dockerもインストールしてください（Makefileが、ダイジェストで固定したhadolint、gitleaks、Trivyのイメージを実行します）。

```bash
make install-deps-dev   # uv sync --frozen（ロックした依存関係と開発ツール）
make harness-runtime   # SDK と対応する runtime を準備。モデル呼出しなし
make install-hooks      # .pre-commit-config.yaml の Git フック（prek）
# 公式ISO 20022 XSDを取得し、固定したSHA-256で検証
make schemas
# http://127.0.0.1:8000
uv run factory dev
```

`make help` を実行すると、すべてのターゲットを確認できます。CIも同じターゲットを呼び出すため、ローカルで成功すればCIでも成功すると見込めます。

エージェントのプロンプト、Skills、会社のprofileは `.github/` にあります。変更する前に[ハーネスガイド](docs/agent-harness.ja.md)を確認してください。`make harness-check` は、応答を台本化したproviderを実際のSDKで動かして検査し、`make package-check` は、チェックアウトの外にインストールしたwheelを検査します。どちらも `make ci-test` に含まれます。エージェントのループを模擬したものや過去のAzure測定で、これらの検査を代用しないでください。

## ローカルポータル

`http://127.0.0.1:8000` を開き、担当者を選びます。各ページには次に操作する担当者が表示され、ローカル環境では利用者を切り替えるボタンも使えます。AIモデルなしで動かす場合は `baseline` を選んでください。どの実行もA1の後に停止し、専門家のレビューを待ちます。レビューが承認され、有効なSimPermitがそろうと、運用者が再開できます。

| ローカルの利用者 | 役割 |
| --- | --- |
| alice | 申請者、運用者、プログラム管理室（PMO） |
| bob | 委員（CAB）、監査担当者、レジリエンス担当者（SimPermitの発行者） |
| expert | レガシー仕様のレビュー担当者 |
| dave | 2人目の委員 |
| carol | Bank-Aだけを利用できる担当者 |
| agent | 人にしか許可されない操作が拒否されることを確認するための、エージェントのID |

次の画面は、ローカルの `baseline` 実行で撮影したものです（合成データ、2026-12-27）。画面の表示は英語です。

| 不合格の実行と、次に操作する担当者 | 1つの銀行がウェーブを止めている状態 |
| --- | --- |
| ![runのページ：ビルドgw-b-1.3は200件中180件が合格して不合格。次は銀行の監査担当者](docs/images/ui-run-failed.png) | ![ウェーブの準備状況：Bank-Aは準備完了、Bank-Bは必須試験の不合格により準備未完了](docs/images/ui-wave-not-ready.png) |
| **固定したスナップショットに対する委員会の判断** | **監視によるアラートの発生** |
| ![スナップショットのページ：全銀行が準備完了、委員会の承認は2名中0名](docs/images/ui-board-decision.png) | ![監視：Bank-Bで拒否された決済が上限を超え、選べる対応が表示されている](docs/images/ui-monitoring-alert.png) |

## ローカルデモの動画を録画する

`make demo-video` を実行すると、ローカルでの一連の流れを約5分のWebM動画として録画できます。動画には英語の解説音声と短い字幕が付き、Bank-Bの不合格、保留、修正版のビルド、2名の承認、監視のアラートを順に紹介します。既定では `build/demo/local-demo.webm` に出力し、読み上げた文章を同じ場所に `.vtt` として保存します。出力先を変えるには `DEMO_OUT` を設定してください。

[スクリプト](tools/demo_video.py)は空いているポートと一時データを使って専用のポータルを起動するため、実行中の `factory dev` や `.local/` には影響しません。動作はbaselineモードで、クラウドを使わず、製品からモデルを呼び出すこともありません。結果が解説と食い違った場合は、その時点で停止します。Bank-Aの実行とBank-Bの再試験は画面に映しませんが、使うエンドポイントは同じです。なお、1つのスクリプトがすべての役割を演じるため、この動画は、実在の人同士で職務を分離できていることを示すものではありません。

解説音声は、手元の端末で[Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M)（Apache-2.0）を使って合成します。初回の実行時には約350 MBのデータを利用者のキャッシュにダウンロードし、SHA-256で検証します。字幕や解説を変えたいときは、スクリプト内の `SCRIPT` を編集してください。使用するツールのバージョンはスクリプト内で固定しており、プロジェクトの依存関係には含めていません。Chromiumがない場合は、`uv run --with playwright==1.64.0 playwright install chromium` を1回実行します。録画した動画はコミットしないでください。

`--stills docs/images` を付けて実行すると（`uv run tools/demo_video.py --stills docs/images`）、上に掲載したポータルのスクリーンショットも保存されます。掲載しているページを変更したときは、このオプションで撮り直してください。

## ポータルの画面を変更する

ポータルでは、`src/factory/web/templates/` のJinjaテンプレートをサーバー側で描画し、`src/factory/web/static/` にあるスタイルシートとスクリプトを1つずつ使っています。ビルド工程、CDN、フロントエンドの依存関係がないため、閉域網の中でも動作します。

- **案内と規則を区別する。** [guidance.py](src/factory/web/guidance.py)は、サービスが検査するのと同じ状態をもとに、次に操作する人を案内します。ただし、規則を強制するのはすべてサービス側です。規則を変えたときは、案内と `tests/test_web.py` のテストも更新してください。新しい理由コードには、必ず平易な英語の説明を付けます。未知のコードは、コードのまま表示されます。
- **不明な状態を隠さない。** `Unknown`、`Incomplete`、判定のない工程を、成功したかのように表示してはいけません。自動更新に失敗したときも、古いデータを最新のものとして見せないでください。
- **使いやすさを保つ。** JavaScriptが無効な場合、キーボードだけで操作する場合、明るい配色と暗い配色のそれぞれで使えることを保ちます。色だけで情報を伝えないでください。
- **フォームの項目名とJSON応答を変えない。** `scripts/cloud_e2e.py` と `tools/demo_video.py` が利用しています。

## VS CodeからAzure実装の参考情報を調べる

最新のドキュメントや設計ガイダンスは、公式のMCPサーバーを使って調べます。現在の[VS Code Copilotの設定仕様](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)では、ワークスペース直下の `.mcp.json` に、トップレベルの `mcpServers` オブジェクトとして設定を書きます。エディターが管理する従来の `.vscode/mcp.json` 形式は使いません。このリポジトリでは、コントリビューターが同じワークスペース登録を共有できるように、[.mcp.json](.mcp.json) をコミットしています。グローバル設定ではなく、正式なfactory runtimeの機能でもありません。資格情報は書き込まないでください。

登録している参考情報サーバーは次のとおりです。利用時には、クライアントが表示する通常の信頼確認とツールの承認を済ませてください。

| サーバー | トランスポートと設定 | 用途 |
| --- | --- | --- |
| `microsoftLearn` | HTTP：`https://learn.microsoft.com/api/mcp`。ツール：`microsoft_docs_search`、`microsoft_docs_fetch`、`microsoft_code_sample_search` | 最新の公式ドキュメントとコード例の検索。APIキーやサインインは不要（[Microsoft Learn MCP](https://github.com/MicrosoftDocs/mcp)） |
| `azureGuidance` | stdio：下記のコマンド。環境変数：`AZURE_MCP_COLLECT_TELEMETRY=false` | Azure／AIのベストプラクティス、Well-Architectedのサービスガイド、アーキテクチャの推奨事項、Terraform provider／AVMのドキュメント、Bicepスキーマの参照（[Azure MCP](https://github.com/microsoft/mcp/blob/main/servers/Azure.Mcp.Server/README.md)） |

```bash
uvx --from msmcp-azure==3.0.0 azmcp server start --read-only --disable-proxy-tools \
  --tool get_azure_bestpractices_get \
  --tool get_azure_bestpractices_ai_app \
  --tool azureterraformbestpractices_get \
  --tool azureterraform_azurerm_get \
  --tool azureterraform_azapi_get \
  --tool azureterraform_avm_list \
  --tool azureterraform_avm_get \
  --tool azureterraform_avm_versions \
  --tool bicepschema_get \
  --tool cloudarchitect_design \
  --tool wellarchitectedframework_serviceguide_get
```

公式のPythonパッケージを `uvx` の隔離環境で実行し、ツールの仕様を再現できるようにバージョンを固定しています。バージョンを上げるときは、公式リリースを確認したうえで、起動できることと公開されるツールの一覧を改めて検証してください。デプロイ、リソース操作、Terraformのエクスポート、コマンド実行は、サーバー側の明示的な許可リストによって除外しており、さらに読み取り専用モードでも制限しています。この登録では、外部プロキシツールの検出とテレメトリの収集も無効にしています。拡張機能が提供する既存のAzure MCPサーバーは別のものなので、このファイルの制限は適用されません。

登録したら、**MCP: List Servers** でサーバーを起動または再起動し、使用するCopilotセッションでドキュメントを検索できることを確認します。設定ファイルがあるだけでは、VS Codeがサーバーを検出できたとは限りません。実装に入る前に最新の公式情報を調べ、得られた助言がこのリポジトリの制約に合うかどうかを確かめてください。機密コード、顧客データ、本番ログは決して送信しないでください。この登録によって、Azureリソースがデプロイされたり、移行の証拠が承認されたりすることはありません。

同じファイルには `factoryHarness` のエントリもありますが、正本は `.github/mcp.json` の登録です。両者が一致していることをテストで検査しているため、変更するときは両方を同時に更新してください。制約付きで動くfactoryのSDK runtimeには、これらの参考情報サーバーは引き継がれません。

## 守るべき規則

正本は[Copilotとコントリビューター向けの作業規約](.github/instructions/factory.instructions.md)です。ここでは要点だけを挙げます。

- **合成データだけを使う。** 実在の顧客データ、決済電文、銀行のソースコード、本番ログを、プロンプト、Issue、テスト、フィクスチャに含めてはいけません。
- **期待値を手で編集しない。** `kit/cases`、`kit/rules`、`golden/`、`banks/` は `tools/gen_kit.py` で再生成します。再生成して差分が出ると、CIは失敗します。各資産が生成、コピー、ダウンロード、手書きのどれに当たるかと、それぞれの変更方法は、[検証の資産](docs/validation.ja.md#12-検証用資産の出どころ)にまとめています。
- **オラクルの規則はデータとして変更する。** DemoProfile v1を変えるときは、`accelerator/packs/payments_iso20022/pack.json` を編集します（`tools/gen_kit.py` がキットにコピーします）。宣言的オラクルは、`tests/fixtures/oracle_parity.json` に固定した判定を常に再現できなければなりません。意図して規則を変える場合は、フィクスチャを更新するのではなく、パックの新しいバージョンと新しい証拠を用意してください（ADR-I11）。
- **アクセラレーターを単独で成り立たせる。** `accelerator/`（verigate）では、`factory` や `tools` のimport、親ディレクトリのパスのハードコード、`accelerator/` の外へのリンクを禁止しています。文書にも、ホスト側のプロジェクトに固有の表現は書きません。これらはアクセラレーター自身のテストで検査しています（ADR-I12）。コア、パック、サンプルシステムを変えたときは、`uv run --frozen verigate evaluate --out accelerator/evidence` で証拠を再生成します。EV-PARITY、EV-DERIVED、EV-MUTATION、EV-PORTABILITYを昇格したときは、`uv run --frozen python tools/accelerator_eval.py --sync-case-study` で事例研究にある複製を更新します。`make accelerator-standalone`（`make ci-test` に含まれます）は、このリポジトリの外にコピーしたディレクトリで動作を確認します。
- **オラクルの独立性を保つ。** `src/factory/oracle/` から、`factory.sut` やエージェントのモジュールをimportしないでください。
- **合否、承認、アラートをLLMに判断させない。** エージェントの機能を増やすときは、プローブカタログ（`kit/probes/catalog.json`）に型付きの項目として追加します。
- **本番環境への経路を作らない。** 実際の決済システムの切り替え、切り戻し、障害注入ができるエンドポイント、ツール、資格情報を追加してはいけません。

## ホワイトペーパーを変更する（GitHub Pages）

GitHub Pagesで公開するホワイトペーパーは、[site/](site/)にあります。`page.en.html`と`page.ja.html`の2ページで、1つのスタイルシートと`site/images/`の画像を共有しています。[ビルドツール](tools/build_site.py)を使うと、言語ごとに1つの自己完結したファイルにまとめられます。

```bash
make site-data   # 例に使うゲートウェイか証拠を変えたら site/data.json を計算し直す
make site-check  # データの鮮度、両言語の構造の一致、リンクを検査する。make ci-test に含まれる
make site        # build/site/index.html と build/site/ja/index.html を書き出す
```

ブラウザーで読むには、リポジトリのルートでビルドしてから、ローカルサーバーを起動します。

```bash
make site
python3 -m http.server 8765 --bind 127.0.0.1 --directory build/site
```

英語版は<http://localhost:8765/>、日本語版は<http://localhost:8765/ja/>で開けます。サーバーを止めるときは`Ctrl+C`を押してください。内容を変更した場合は、`make site`をもう一度実行してページを再読み込みします。その間、サーバーは起動したままで構いません。HTMLファイルを直接開いて読むこともできますが、その場合、言語を切り替えるリンクは機能しません。

- **作業の報告ではなく、読者の判断に役立つ主張を書きます。** 10の章は、移行の可否を判断する読者の問いに1つずつ答えるものです。結果には条件と限界を添え、不利な結果も残します。実装の詳細は文書に任せます。
- **操作できる部品は2つだけにします。** 各章へリンクする目次と、既定のダークからライトへCSSだけで切り替えるチェックボックスです。スクリプトとボタンはビルドツールが拒否します。
- 色は`site/style.css`の先頭にある変数から選び、両方のテーマ、狭い画面、印刷プレビューで表示を確かめます。
- `site/data.json`にある測定値は、手で書き写さず、`{{kpi.mandatory}}`のようなプレースホルダーで読み込みます。
- `site/images/cover.jpg`は、このページへのリンクが他のサイトで紹介されるときに表示される画像です。
- リポジトリのファイルへのリンクは、`href="repo:docs/prd.md#anchor"`の形式で書きます。リンク先はビルドツールが検査し、日本語ページでは日本語版のファイルに置き換えます。
- 変更は両言語に同時に反映します。自動検査で比較するのは構造だけで、意味までは確認できないため、両方の本文を読み比べてください。
- 他のサイトからは何も読み込まないでください。読み込もうとしても、ページに設定したContent Security Policyによって遮断されます。

[pages.yml](.github/workflows/pages.yml)は、Pull Requestのたびにページをビルドし、成果物として保存します。デプロイするのは、公開リポジトリの`main`からだけです。公開リポジトリでは、最初に一度だけ**Settings > Pages > Source**を**GitHub Actions**に設定してください。

## 公開用スナップショット

内部文書と開発履歴を含む非公開リポジトリを、正本として維持します。公開するのは、[公開用スナップショットスクリプト](scripts/public_snapshot.sh)で生成したスナップショットだけです。

```bash
make public-snapshot
# または、このチェックアウトの外にある空の出力ディレクトリを指定する：
make public-snapshot PUBLIC_OUT=/absolute/path/to/empty-directory
```

このコマンドを実行するには作業ツリーがクリーンでなければならず、エクスポートの対象も`HEAD`だけなので、先にソースの変更をコミットしておきます。`PUBLIC_OUT`を省略するか空にすると、`${TMPDIR:-/tmp}`の下に一意の一時ディレクトリを作成し、成功時にその絶対パスを表示します。`TMPDIR`には、チェックアウトの外にあるディレクトリを指定してください。出力はレビューのために残しておくので、不要になったら手動で削除します。

このコマンドは、`docs/internals/`を除外し、対応している証拠の識別子（デプロイしたAzureリソースの名前を含む）をマスクしたうえで、証拠索引を再生成します。続いて、初期コミットを1件だけ含む独立したGitリポジトリを作成し、公開範囲の境界、文書、関連するテストを検査します。実行のマニフェスト（`EV-RUN*.json`）に記録されているファイルのハッシュは、マスク後の複製ではなく元の記録に対する値です。pushやリポジトリの公開範囲の変更は行わないため、生成されたファイルとコミットのメタデータを確認してから公開してください。出力先を明示する場合は、ソースリポジトリの外にある空のディレクトリを指定します。既存のファイルが上書きされることはありません。

## Pull Requestを出す前に

CIと同じ検査をローカルで実行してください。

```bash
make ci-test           # ロックファイル、整形、lint、型、文書、解説ページ、キット再現性、テスト（カバレッジ下限）、決定論の評価、単独のアクセラレーター
make iac               # terraform fmt/init/validate/test（モック provider）と tflint
make ci-lint           # actionlint + zizmor、shellcheck、hadolint（Docker）
make hooks-check       # 全ファイルに対する全 Git フック
make ci-test-security  # pip-audit、Git 履歴の gitleaks、Trivy（Docker）
```

`make audit` は、コミット済みのロックファイルから、すべてのグループとextrasを含む外部依存関係をハッシュ付きでエクスポートします。
ローカルのワークスペースパッケージ（ルートプロジェクトと `verigate`）には配布物のハッシュがないため、
`uv export --no-emit-workspace` で除外していますが、これらのパッケージの外部依存関係は監査の対象に含まれます。ハッシュの検証と厳格な監査も有効なままです。

各ターゲットは、次のコマンドをまとめたものです。Makeを使わずに直接実行することもできます。

```bash
uv lock --check
uv run ruff check src tests tools accelerator && uv run ruff format --check src tests tools accelerator
uv run pyright
uv run python tools/gen_kit.py && git diff --exit-code -- kit/cases kit/rules golden banks
uv run pytest -q --cov=factory --cov=verigate   # pyproject.toml のカバレッジ下限を下回ると失敗
uv run python tools/check_docs.py
uv run python tools/evidence_index.py --check
uv run python tools/check_public.py
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra init -backend=false && terraform -chdir=infra validate
# モック provider で、オプトイン機能が既定で無効であることを確認
terraform -chdir=infra test
tflint --chdir=infra --recursive
```

Dockerがない場合は、`make docker-lint HADOLINT_RUN=hadolint` や `make security-scan TRIVY_RUN=trivy` のように、ローカルにあるバイナリを指定してください。イメージのビルドにローカルのネットワーク設定が必要な場合は、TLS検証を無効にせず、ビルドフラグで渡します（例：`make docker-build DOCKER_BUILD_FLAGS='--build-arg HTTPS_PROXY=http://proxy.example:3128'`）。プロキシのビルド引数は、イメージの設定には残りません。

カバレッジの下限（`pyproject.toml` の `fail_under`）は、引き上げることしか認めていません。変更を通すために下限を下げたり、検査を省略したりしないでください。gitleaksの検出が誤検知だった場合は、`.gitleaks.toml` に範囲を絞った条件（ルール、パス、一致文字列）を追加し、Pull Requestでその理由を説明します。

SQL Serverの方言による違い（文字列長、`IS 1` など）は、CIの `sqlserver-dialect` ジョブで検査しています。手元で確認する場合は、SQL Serverを起動して `DATABASE_URL_TEMPLATE` を設定し、`tests/test_platform.py` と `tests/test_web.py` を実行します（値の形式は [ci.yml](.github/workflows/ci.yml) を参照）。
このとき使うデータベースは、破棄しても問題のないテスト専用のものに限り、事前に `bank_a`、`bank_b`、`federation` を作成しておきます。テンプレートを設定していると、`env` フィクスチャが各テストの前に3つのデータベースすべてからアプリケーションのテーブルを削除するためです。一時的な `DATA_DIR` を使うだけでは、これらのデータベースは分離されません。

### GitHubワークフロー

ローカルとCIでは、[Makefile](Makefile)を通じて同じ検査を実行します（`make help`）。GitHubの設定、テンプレート、Copilotの規則は[.github/](.github/)に置いています。actionはコミットSHAで固定し、checkoutの資格情報を残さない設定にしています。

| ワークフロー | 検査または処理の内容 |
| --- | --- |
| [ci](.github/workflows/ci.yml) | ロックファイル、lint、型、文書、キットの再生成、テスト（カバレッジ下限80%）、決定論的な証拠、SQL Server 2022、Terraformとtflint、Trivy、イメージの分離。結果は`ci-gate`で集約（SQL ServerでのテストはAzure SQL自体のテストではない） |
| [lint](.github/workflows/lint.yml) | actionlint、zizmor、shellcheck、hadolint |
| [security](.github/workflows/security.yml)、[codeql](.github/workflows/codeql.yml) | pip-audit、gitleaks、Trivyによるファイルシステムのスキャン。CodeQLの `security-extended` |
| [kit-release](.github/workflows/kit-release.yml)、[deploy](.github/workflows/deploy.yml) | ビルド来歴付きの試験キットの作成。OIDCを使った、イメージの証明付きの `azd deploy` |
| [eval](.github/workflows/eval.yml)、[scorecard](.github/workflows/scorecard.yml) | `EVAL_JOB` を設定した場合の、VNet内のJobでの評価。リポジトリが公開されている場合のOpenSSF Scorecard |

`main` のルールセットでは、`ci-gate`、`lint`、`security`、`codeql` を必須にします。ただし、ルールセットを使えるのは、公開リポジトリか有料プランの場合だけです。同様に、コードスキャンの結果をアップロードするには公開リポジトリかGitHub Advanced Securityが、証明には公開リポジトリかGitHub Enterprise Cloudが必要です。非公開リポジトリでは、`GHAS_ENABLED` と `ATTESTATIONS_ENABLED` を `true` にしない限り、結果はSARIFの成果物として残るだけです。

## コミットとPull Request

- 1つのPull Requestには、目的を1つだけ含めます。設計判断を変える場合は、ADR（`docs/adr/`）を追加または更新してください。
- 証拠（`docs/evidence/`）の数値を変える場合は、取得方法と実行環境（ローカル／Azure）を説明に記載します。
- GitHub Actionsのactionは、すべて完全なコミットSHAで固定してバージョンをコメントで添え、checkoutには `persist-credentials: false` を指定します。守られていないと `make workflow-lint` が失敗します。
- Pull Requestを作成するときは、[テンプレート](.github/pull_request_template.md)のチェックリストを使ってください。Issueは[Issueフォーム](.github/ISSUE_TEMPLATE/)から起票します。

## ドキュメント

英語の `name.md` を正本とし、同じディレクトリに完全な日本語訳を `name.ja.md` として置きます。ADR番号は変更せず、ファイル名の語幹には英語のASCII文字を使います（ADRは `ADR-<ID>_<kebab-slug>`）。更新するときは、両言語の文書とリンクを同じ変更に含めてください。ログ、ツールが認識するファイル、`synthetic/legacy-gateway/` 配下にある評価入力用のMarkdownは、例外として明示しています。

詳細は[AGENTS.md](AGENTS.md)と[文書用のinstructions](.github/instructions/documentation.instructions.md)を参照してください。証拠索引は `uv run python tools/evidence_index.py` で再生成し、測定値を手で書き写さないでください。文書を変更したら、上に挙げた3つの文書検査を実行します（`make docs-check`）。自動検査に通っても、訳文全体のレビューは別途必要です。

## セキュリティ

脆弱性を見つけたときは、公開のIssueには書かず、[SECURITY.md](SECURITY.ja.md)の手順に従って報告してください。
