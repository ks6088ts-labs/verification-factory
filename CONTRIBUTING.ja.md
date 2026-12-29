# コントリビューションガイド

[English](./CONTRIBUTING.md) | 日本語

## 変更の進め方

1. **要求を示す。** [PRD](docs/prd.ja.md)のユーザーストーリーか要求にリンクする。新しい要求なら、受入条件と合格線を先に書く。
2. **判断を記録する。** 設計が変わる場合は[ADR](docs/adr/README.ja.md)に残す。
3. **実装する。** AIを使ってよい。ただし、渡すのは合成の資料か機密でない資料だけにする。結果には自分が責任を持つ。
4. **確かめる。** [CIと同じコマンド](#pull-requestを出す前に)を使う。不合格なら、コードか設計を変える。合格線は決して下げない。
5. **測る。** 動作について何かを主張するなら測定する。失敗した結果も残す。

**この資産を別の場所で再利用した場合は、** その経験も貢献になる。知らせてほしい内容は[再利用ガイド](./docs/reuse.ja.md#10-分かったことを知らせる)にある。

## 開発環境

前提：Python 3.13、[uv](https://docs.astral.sh/uv/)、GNU Make、Terraform、[tflint](https://github.com/terraform-linters/tflint)。イメージ・Dockerfile・セキュリティのスキャンにはDockerも必要である（Makefileはダイジェストで固定したhadolint、gitleaks、Trivyのイメージを実行する）。

```bash
make install-deps-dev   # uv sync --frozen（ロックした依存関係と開発ツール）
make harness-runtime   # SDK と対応する runtime を準備。モデル呼出しなし
make install-hooks      # .pre-commit-config.yaml の Git フック（prek）
# 公式ISO 20022 XSDを取得し、固定したSHA-256で検証
make schemas
# http://127.0.0.1:8000
uv run factory dev
```

`make help` で全ターゲットを表示する。CIも同じターゲットを呼ぶため、ローカルで成功すればCIでも成功する見込みが高い。

Agent のプロンプト、Skills、会社 profile は `.github/` に置く。変更前に[ハーネスガイド](docs/agent-harness.ja.md)を参照する。`make harness-check` は実 SDK を台本化した provider で動かし、`make package-check` は checkout 外へインストールした wheel を検証する。両方とも `make ci-test` に含む。模擬 Agent ループや旧 Azure 測定を、これらの検査の代わりにしない。

## ローカルポータル

`http://127.0.0.1:8000` を開き、担当者を選ぶ。各ページには次の担当者が表示され、ローカルでは利用者を切り替えるボタンも出る。AIモデルを使わない場合は `baseline` を選ぶ。すべての実行はA1の後に専門家のレビューを待って停止し、承認されたレビューと有効なSimPermitを使って運用者が再開する。

| ローカルの利用者 | 役割 |
| --- | --- |
| alice | 申請者、運用者、プログラム管理室（PMO） |
| bob | 委員（CAB）、監査担当者、レジリエンス担当者（SimPermitを発行する） |
| expert | 旧仕様の確認者 |
| dave | 2人目の委員 |
| carol | Bank-Aだけを利用できる |
| agent | 人だけの操作が拒否されることを確かめるエージェントのID |

ローカルの `baseline` 実行の画面（合成データ、2026-12-27）。画面の表示は英語である。

| 不合格の実行と、次の担当者 | 1行がウェーブを止める |
| --- | --- |
| ![runのページ：ビルドgw-b-1.3は200件中180件が合格して不合格。次は銀行の監査担当者](docs/images/ui-run-failed.png) | ![ウェーブの準備状況：Bank-Aは準備完了、Bank-Bは必須試験の不合格により未準備](docs/images/ui-wave-not-ready.png) |
| **固定したスナップショットに対して委員会が判断する** | **監視が警報を出す** |
| ![スナップショットのページ：全行が準備完了、委員会の承認は2名中0名](docs/images/ui-board-decision.png) | ![監視：Bank-Bで拒否された決済が上限を超え、選べる対応が表示されている](docs/images/ui-monitoring-alert.png) |

## ローカルデモの動画を録画する

`make demo-video` は、ローカルの流れ全体を、英語の解説音声と短い字幕を付けた約5分のWebMに録画する。内容は、Bank-Bの不合格、保留、修正版、2名の承認、監視のアラートである。既定の出力先は `build/demo/local-demo.webm` で、話した文を隣に `.vtt` として書き出す。出力先は `DEMO_OUT` で変更する。

[スクリプト](tools/demo_video.py)は、空いているポートと一時データで専用のポータルを起動するため、実行中の `factory dev` と `.local/` には触れない。baselineモード（クラウドを使わず、製品はモデルを呼び出さない）で動き、結果が解説と異なれば停止する。Bank-Aの実行とBank-Bの再試験は、同じエンドポイントを使って画面外で行う。1つのスクリプトが全員の役を演じるため、実在の人の間の職務分離を示すものではない。解説音声は手元の端末で[Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M)（Apache-2.0）を使って合成する。初回は約350 MBを利用者のキャッシュへダウンロードし、SHA-256で検証する。字幕や解説を変えるには、スクリプト内の `SCRIPT` を編集する。使うツールはプロジェクトの依存関係ではなく、スクリプト内で固定している。Chromiumがなければ、`uv run --with playwright==1.64.0 playwright install chromium` を1回実行する。動画はコミットしない。

`--stills docs/images`（`uv run tools/demo_video.py --stills docs/images`）を付けると、上記のポータルのスクリーンショットも保存する。写っているページを変えたら実行する。

## ポータルの画面を変更する

ポータルは、`src/factory/web/templates/` のJinjaテンプレートをサーバー側で描画し、`src/factory/web/static/` のスタイルシート1つとスクリプト1つを使う。ビルド工程、CDN、フロントエンドの依存関係はないため、閉域網の中でも動く。

- **案内は規則ではない。** [guidance.py](src/factory/web/guidance.py)は、サービスが検査するのと同じ状態から、次に誰が操作するかを伝える。規則はすべてサービスが強制する。規則を変えたら、案内と `tests/test_web.py` の試験も変える。新しい理由コードには必ず平易な英語の説明を付ける。未知のコードはそのまま表示する。
- **Unknownを見えるままにする。** `Unknown`、`Incomplete`、判定のない工程を成功のように見せない。自動更新に失敗したとき、古いデータを現在のものとして見せない。
- **ページを使える状態に保つ。** JavaScriptなし、キーボードだけ、明るい配色と暗い配色のどれでも使えるようにする。色だけに頼らない。
- **フォームの項目名とJSON応答を維持する。** `scripts/cloud_e2e.py` と `tools/demo_video.py` が使っている。

## VS Code で Azure 実装の参考情報を参照する

最新のドキュメントと設計ガイダンスには公式 MCP サーバーを使う。現在の [VS Code Copilot の設定仕様](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)では、従来のエディター管理形式である `.vscode/mcp.json` ではなく、ワークスペース直下の `.mcp.json` とトップレベルの `mcpServers` オブジェクトを使う。このリポジトリは、コントリビューターが同じワークスペース登録を共有できるよう [.mcp.json](.mcp.json) を Git 管理する。これはグローバル設定でも正式な factory runtime の能力でもなく、資格情報を含めてはならない。

このファイルは次の参考情報サーバーを登録する。クライアントの通常の信頼確認とツール承認を行う。

| サーバー | トランスポートと設定 | 用途 |
| --- | --- | --- |
| `microsoftLearn` | HTTP：`https://learn.microsoft.com/api/mcp`。ツール：`microsoft_docs_search`、`microsoft_docs_fetch`、`microsoft_code_sample_search` | 最新の公式ドキュメントとコード例。API キーやサインインは不要（[Microsoft Learn MCP](https://github.com/MicrosoftDocs/mcp)） |
| `azureGuidance` | stdio：下記のコマンド。環境変数：`AZURE_MCP_COLLECT_TELEMETRY=false` | Azure／AI のベストプラクティス、Well-Architected のサービスガイド、アーキテクチャの推奨事項、Terraform provider／AVM のドキュメント、Bicep スキーマ（[Azure MCP](https://github.com/microsoft/mcp/blob/main/servers/Azure.Mcp.Server/README.md)） |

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

公式 Python パッケージは `uvx` の隔離環境で実行し、ツール契約の再現性のために版を固定する。更新時は公式リリースを確認し、起動と公開ツール一覧を再検証する。サーバー側の明示的な許可リストにより、デプロイ、リソース操作、Terraform のエクスポート、コマンド実行を除外する。読み取り専用モードを追加の制約とし、この登録では外部プロキシツールの検出とテレメトリ収集を無効にする。既存の拡張機能が提供する Azure MCP サーバーは別であり、このファイルの制約は適用されない。

登録後は **MCP: List Servers** でサーバーを起動または再起動し、目的の Copilot セッションでドキュメント検索を確認する。設定だけでは VS Code による検出は証明されない。実装前に最新の公式出典を求め、助言をこのリポジトリの制約と照合する。機密コード、顧客データ、本番ログは送信しない。この登録は Azure リソースのデプロイでも移行証拠の承認でもない。

同じファイルには `factoryHarness` エントリも含み、その正本の登録は `.github/mcp.json` に維持する。テストにより両エントリを同一に保つため、変更するときは両方を同時に更新する。factory の制約付き SDK runtime は、これらの参考情報サーバーを継承しない。

## 守ること

[Copilot・コントリビューター向けの作業規約](.github/instructions/factory.instructions.md)が正本である。要点は次のとおり。

- **合成データだけを使う。** 実在の顧客データ・決済電文・銀行のソースコード・本番ログを、プロンプト・Issue・テスト・フィクスチャに入れない。
- **正解を手で編集しない。** `kit/cases`、`kit/rules`、`golden/`、`banks/` は `tools/gen_kit.py` で再生成する。CIは再生成の差分があると失敗する。どの資産が生成、コピー、ダウンロード、手書きのどれで、それぞれをどう変えるかは[検証の資産](docs/validation.ja.md#12-検証の資産はどこから来たか)にある。
- **オラクルの規則はデータである。** DemoProfile v1は`accelerator/packs/payments_iso20022/pack.json`で変更する（`tools/gen_kit.py`がキットへコピーする）。宣言的オラクルは`tests/fixtures/oracle_parity.json`に固定した判定を再現し続けなければならない。意図した規則の変更には、フィクスチャの更新ではなく、新しいパックの版と新しい証拠が必要である（ADR-I11）。
- **アクセラレーターは単独で成り立つ。** `accelerator/`（verigate）は`factory`や`tools`をimportせず、親のパスをハードコードせず、自分の外へリンクせず、その文書にはホストのプロジェクト固有の用語を書かない。これはその試験が強制する（ADR-I12）。コア、パック、例のシステムを変えたら、`uv run --frozen verigate evaluate --out accelerator/evidence`で証拠を再生成する。EV-PARITY、EV-DERIVED、EV-MUTATION、EV-PORTABILITYを昇格したら、`uv run --frozen python tools/accelerator_eval.py --sync-case-study`で事例研究の複製を更新する。`make accelerator-standalone`（`make ci-test`に含む）は、本リポジトリの外に複製したディレクトリを動かす。
- **オラクルを独立させる。** `src/factory/oracle/` から `factory.sut` やエージェントのモジュールを import しない。
- **合否・承認・警報をLLMに決めさせない。** エージェントの能力はプローブ目録（`kit/probes/catalog.json`）に型付きで追加する。
- **本番への経路を作らない。** 実決済システムを切り替え・切り戻し・障害注入できるエンドポイント・ツール・資格情報を追加しない。

## 解説ページを変更する（GitHub Pages）

[site/](site/)には、ソフトウェアエンジニア向けの対話型ガイドがある。`page.en.html`と`page.ja.html`の2ページが、1つのスタイルシートと1つのスクリプトを共有する。[ビルドツール](tools/build_site.py)が、言語ごとに自己完結した1つのファイルにまとめる。

```bash
make site-data   # シミュレーター、規則、verigate、証拠を変えたら site/data.json を計算し直す
make site-check  # データの鮮度、両言語の構造の一致、リンクを検査する。make ci-test に含まれる
make site        # build/site/index.html と build/site/ja/index.html を書き出す
```

ガイドをブラウザーで読むには、リポジトリのルートでビルドし、ローカルのサーバーを起動する。

```bash
make site
python3 -m http.server 8765 --bind 127.0.0.1 --directory build/site
```

英語は<http://localhost:8765/>、日本語は<http://localhost:8765/ja/>を開く。サーバーは`Ctrl+C`で止める。変更したら`make site`をもう一度実行し、ページを再読み込みする。サーバーは起動したままでよい。HTMLファイルを直接開いてもよいが、言語を切り替えるリンクは働かない。

- `site/data.json`にある測定値やシミュレーターの結果を、手で書かない。`{{kpi.rules}}`のような埋め込みで読む。
- リポジトリのファイルには`href="repo:docs/prd.md#anchor"`でリンクする。リンク先はビルドツールが検査し、日本語ページでは日本語のファイルを使う。
- 両言語を同時に変える。検査が比べるのは構造だけで、意味は比べない。両方の本文を読んで確かめる。
- 他のサイトから何も読み込まない。ページ内のContent Security Policyが遮断する。

[pages.yml](.github/workflows/pages.yml)は、Pull Requestのたびにガイドをビルドし、成果物として残す。配置するのは、公開リポジトリの`main`からだけである。公開リポジトリでは、最初に一度だけ**Settings > Pages > Source**を**GitHub Actions**にする。

## 公開用スナップショット

内部文書と開発履歴を含むPrivateリポジトリを正本として維持する。公開するのは[公開用スナップショットスクリプト](scripts/public_snapshot.sh)が生成したものだけにする。

```bash
make public-snapshot
# または、このチェックアウトの外にある空の出力ディレクトリを指定する：
make public-snapshot PUBLIC_OUT=/absolute/path/to/empty-directory
```

先にソースの変更をコミットする。このコマンドはクリーンな作業ツリーを必要とし、`HEAD`だけをエクスポートする。`PUBLIC_OUT`を省略するか空にすると、`${TMPDIR:-/tmp}`の下に一意の一時ディレクトリを作成し、成功時にその絶対パスを表示する。`TMPDIR`はチェックアウトの外に置く。出力はレビュー用に保持されるため、不要になったら手動で削除する。

このコマンドは`docs/internals/`を除外し、対応する証跡の識別子（配置したAzureリソースの名前を含む）をマスクし、証拠索引を再生成し、初期コミット1件の独立したGitリポジトリを作成して、公開境界・文書・関連テストを検査する。実行のマニフェスト（`EV-RUN*.json`）にあるファイルのハッシュは、マスク後の複製ではなく、元の記録のものである。pushやリポジトリの公開範囲の変更は行わない。公開前に生成ファイルとコミットのメタデータを確認する。出力先を明示する場合は、ソースリポジトリの外にある空のディレクトリにする。既存ファイルは上書きしない。

## Pull Requestを出す前に

CIと同じ検査をローカルで実行する。

```bash
make ci-test           # ロックファイル、整形、lint、型、文書、解説ページ、キット再現性、テスト（カバレッジ下限）、決定論の評価、単独のアクセラレーター
make iac               # terraform fmt/init/validate/test（モック provider）と tflint
make ci-lint           # actionlint + zizmor、shellcheck、hadolint（Docker）
make hooks-check       # 全ファイルに対する全 Git フック
make ci-test-security  # pip-audit、Git 履歴の gitleaks、Trivy（Docker）
```

`make audit` は、コミット済みのロックファイルから全グループ・全 extras の外部依存関係をハッシュ付きでエクスポートする。
配布物のハッシュを持たないローカルのワークスペースパッケージ（ルートプロジェクトと `verigate`）は
`uv export --no-emit-workspace` で除外するが、それらの外部依存関係は監査対象に残す。ハッシュ検証と厳格な監査は引き続き有効である。

各ターゲットは次のコマンドを包んでおり、Makeなしでも実行できる。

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

Dockerがない場合は、`make docker-lint HADOLINT_RUN=hadolint` や `make security-scan TRIVY_RUN=trivy` のようにローカルのバイナリを指定する。Image のビルドにローカルのネットワーク設定が必要な場合は、TLS 検証を無効化せずにビルドフラグを渡す。例：`make docker-build DOCKER_BUILD_FLAGS='--build-arg HTTPS_PROXY=http://proxy.example:3128'`。Proxy のビルド引数は image の設定に残らない。

カバレッジ下限（`pyproject.toml` の `fail_under`）は引き上げるだけにする。変更を通すために下限を下げたり検査を省略したりしない。gitleaksの検出が誤検知の場合は、`.gitleaks.toml` に狭い条件（ルール・パス・一致文字列）で追加し、Pull Requestで理由を説明する。

SQL Serverの方言差（文字列長、`IS 1` など）はCIの `sqlserver-dialect` ジョブで検査する。手元で確かめる場合は、SQL Serverを起動して `DATABASE_URL_TEMPLATE` を設定し、`tests/test_platform.py` と `tests/test_web.py` を実行する（値の形式は [ci.yml](.github/workflows/ci.yml) を参照）。
破棄可能なテスト専用DBだけを使い、事前に `bank_a`、`bank_b`、`federation` を作成する。テンプレートが設定されている場合、`env` フィクスチャは各テストの前に3つのDBすべてのアプリ用テーブルを削除する。一時的な `DATA_DIR` だけでは、これらのDBは分離されない。

### GitHubワークフロー

[Makefile](Makefile)がローカルとCIで同じ検査を実行する（`make help`）。GitHubの設定、テンプレート、Copilotの規則は[.github/](.github/)にある。actionはコミットSHAで固定し、checkoutの資格情報を残さない。

| ワークフロー | 検査または処理の内容 |
| --- | --- |
| [ci](.github/workflows/ci.yml) | ロックファイル、lint、型、文書、キットの再生成、テスト（カバレッジ下限80%）、決定論の証拠、SQL Server 2022、Terraformとtflint、Trivy、イメージの分離。`ci-gate`が結果をまとめる。SQL Serverの試験はAzure SQL自体の試験ではない |
| [lint](.github/workflows/lint.yml) | actionlint、zizmor、shellcheck、hadolint |
| [security](.github/workflows/security.yml)、[codeql](.github/workflows/codeql.yml) | pip-audit、gitleaks、Trivyのファイルシステム検査。CodeQLの `security-extended` |
| [kit-release](.github/workflows/kit-release.yml)、[deploy](.github/workflows/deploy.yml) | ビルド来歴付きの試験キット。イメージの証明を伴う、OIDCでの `azd deploy` |
| [eval](.github/workflows/eval.yml)、[scorecard](.github/workflows/scorecard.yml) | `EVAL_JOB` 設定時のVNet内Jobでの評価。リポジトリ公開時のOpenSSF Scorecard |

`main` のルールセットで `ci-gate`、`lint`、`security`、`codeql` を必須にする。ルールセットには公開リポジトリか有料プランが必要である。コードスキャン結果のアップロードには公開リポジトリかGitHub Advanced Securityが、証明には公開リポジトリかGitHub Enterprise Cloudが必要である。非公開リポジトリでは、`GHAS_ENABLED` と `ATTESTATIONS_ENABLED` を `true` にしない限り、結果はSARIF成果物として残る。

## コミットとPull Request

- 1つのPull Requestには1つの目的だけを含める。設計判断を変える場合は ADR（`docs/adr/`）を追加・更新する。
- 証拠（`docs/evidence/`）の数値を変える場合は、取得方法と実行環境（ローカル／Azure）を説明に書く。
- GitHub Actionsのactionはすべて完全なコミットSHAで固定してバージョンをコメントで添え、checkoutには `persist-credentials: false` を指定する。守らないと `make workflow-lint` が失敗する。
- [Pull Requestテンプレート](.github/pull_request_template.md)のチェックリストを使う。Issueは[Issueフォーム](.github/ISSUE_TEMPLATE/)で起票する。

## ドキュメント

英語の `name.md` を正本、同じディレクトリの `name.ja.md` を完全な日本語訳とする。ADR番号を維持し、語幹は英語のASCII（ADRは `ADR-<ID>_<kebab-slug>`）とし、両言語と参照を同じ変更で更新する。履歴ログ、ツール認識用ファイル、`synthetic/legacy-gateway/` 配下の評価入力Markdownは明示的な例外である。

[AGENTS.md](AGENTS.md)と[文書用instructions](.github/instructions/documentation.instructions.md)を参照する。証跡索引は `uv run python tools/evidence_index.py` で再生成し、測定値を手で転記しない。上記の文書検査3つを実行する（`make docs-check`）。自動検査は全文の翻訳レビューを代替しない。

## セキュリティ

脆弱性は公開のIssueに書かず、[SECURITY.md](SECURITY.ja.md) の手順で報告する。
