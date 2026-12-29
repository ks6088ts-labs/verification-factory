# ADR-I10 設定駆動の Copilot SDK ハーネスを実行環境間で共用する

[English](./ADR-I10_shared-copilot-sdk-harness.md) | 日本語

| 項目 | 内容 |
| --- | --- |
| 状態 | 設計採用。ワーカーは2026-12-12に既定の設定でAzureで動いた。IDEの入口とホスト型はローカルのみ |
| 初版／改訂 | 2026-11-24 |
| 関連 | PRD 14.1.2、14.1.6、US-09、US-19、US-21、NFR-12、NFR-14、ADR-I02、I07、I08 |

AIエージェントを設定する技術者、またはその実行環境を更新する技術者のための記録である。すべてのエージェントはGitHub Copilot SDKで動き、共通のハーネスが権限と予算を強制する。会社ごとのプロンプト、ツール、モデル、上限は、Pythonのコードではなく、レビュー済みの設定ファイルで決める。IDEやコマンドラインから正式な実行を始められるが、そこでの会話は下書きにすぎない。

## 背景と選択肢

プロンプト、ツール、モデル、予算が、PythonのコードとAgent Frameworkに結び付いていた。会社に合わせて調整するには、コードを変える必要があった。同じ文章をIDEに写しても、強制の仕組みは付いてこなかった。

| 選択肢 | 判断 |
| --- | --- |
| Markdownの文字列と、別々のIDE用・アプリ用のループ | 不採用。文章を共用しても、権限、予算、検証は共用されない |
| MCPの背後にAgent Frameworkを置く | 実現可能だが不採用。方向は、Copilot SDKという一つの基盤への統一である |
| IDEのネイティブなエージェントが正式な実行を証明する | 不採用。すべての制約が引き継がれるわけではなく、会話は判定ではない |
| **Copilot SDK＋レビュー済みの設定バンドル＋共通のガード付きランナー** | 採用。IDEとCLIは同じ正式実行のサービスを呼び、IDEの会話は下書きのままとする |
| SDK v2が既定とする、ネイティブなプロセス内の実行環境 | 不採用。ネイティブコードのクラッシュがアプリを止め得る。クライアントごとに、HOME、環境、作業ディレクトリの分離も保つ必要がある |

## 決定

[共通の不変条件](./README.ja.md#共通の不変条件)を適用する。ポリシーの結果と、ポリシーを既定で無効にする規則も含む。準備、固定した版、移行については[エージェントハーネスのガイド](../agent-harness.ja.md)で説明する。

**設定。** `.github/agents`、`.github/skills`、`.github/harness`に、役割への指示、Skills、会社のプロファイルを置く。厳格なリゾルバーが、既定のプロファイル1つと会社のプロファイル1つを適用する。個人の設定は使わず、設定に含まれるコードも実行しない。

**実行環境。** `microsoft-copilot-sdk` 2.0.1と実行環境1.0.114に固定し、実行環境はチェックサムで検証する。empty modeで、stdioで通信する管理された子プロセスとして動かす。別の通信方式に切り替えることはない。CAPIを無効にするので、銀行のモデル呼び出しはホストのガード付き接続だけが担う。

**予算の正本。** `CopilotRequestHandler`が要求を受け付け、永続的な予約を保存し、推論を制限し、使用量と出力を確認する。SDKのコールバックだけでは、予算の正本にならない。

**実行ごとに設定を固定する。** バンドルとそのダイジェストは、実行を作るときに固定する。再開した実行は、保存したバンドルを使う。

**IDEの入口。** IDEの`factory-run`は、範囲を限定したMCPツールを使う。APIは、実行を作る前に、期待するバンドルのダイジェストと一致するかを確認する。ブリッジは、許可証の発行、署名、承認、証拠の受理ができない。

**ホステッドエージェント。** ホストで動くA1、A2、A5（理解、変換テスト、証拠の下書き）は、オプトインのままとする。バンドルと機能を検査するv2の契約を使う。ホスト側の使用量が不明なときは、予約を保持する。

**パッケージ。** wheel、アプリのイメージ、hostedイメージには同じ設定を入れる。オラクルの正解データは決して入れない。エンドポイント、ID、国のゲートは配置で決める事項であり、Skillに権限はない。

**置き換える範囲。** この判断は、I02でのAgent Frameworkの選択と、I07でのミドルウェアの接続方法を置き換える。両記録が定めるSQL、安全、ポリシーの意味は変わらない。I08の境界も維持する。SDKを新しくしても、別の国での推論を承認したことにはならない。開発用のCopilotセッションが銀行の証拠になることもない。

## 結果と検証

**試験。**

- 2つの合成会社で、プロファイルだけを変えると、プロンプト、Skills、モデル、ツール、上限が変わる。
- 台本化したモデルのプロバイダーを使い、オフラインで試験する。対象は、SDK、永続化、ホスト実行、MCP、チェックアウトの外に入れたwheelである。
- これらの試験で、ガード、使用量、取り消し、スナップショット、冪等性、再検証を確かめる。
- Makefileのゲートも適用する。

**互換性のない変更。** Agent Frameworkと調整用の環境変数はなくなった。ホストとの契約はv2になり、SDKもv2になった。スナップショットに互換性がない、またはスナップショットがない実行は再開できない。イメージと固定した版は一緒に更新する。v1との互換層は設けない。既存のデータと署名済みの証拠は変えない。

**負担。** 版の合った実行環境を配布する必要がある。1回の応答がトークンの予算を超えることがある。使用量が不確かな場合、記録される量は保守的な予約であり、課金額ではない。

**Azureでの測定。** この実行環境での推論と品質は2026-12-12に測定した。A2の発見率は下がり、gpt-4.1-miniを使うA1の再現率は0.067に落ちた（ADR-I03）。11月の証拠は、この実行環境を対象にしていない。

**未実証。** 低下の原因、負荷をかけたときのオーバーヘッド、他のOS、顧客の受け入れ。

## 再評価・根拠

次のいずれかが起きたら、強制と分離の試験を再実行する。

- SDKまたは実行環境を更新する。
- コールバックまたはwire APIが変わる。
- 役割またはツールを加える。
- IDEのネイティブなエージェントに、より多くの権限を与える。

ハードゲートが失敗しても、非同期でベストエフォートの停止に置き換えてはならない。

根拠：

- [SDK 2.0.1 release](https://github.com/microsoft/copilot-sdk/releases/tag/v2.0.1)、[Python distribution](https://pypi.org/project/microsoft-copilot-sdk/2.0.1/)、[SDK v2移行ガイド](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/v2-breaking-changes.md)、[プロセス内ホスティングの制約](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/setup/in-process-runtime.md)
- [SDK custom agents](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/custom-agents)、[Skills](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/skills)、[discovery](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/customization-locations)、[Empty mode／isolation](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/multi-tenancy)、[usage](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/usage-and-billing)、[credits limits](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/session-limits)、[BYOK](https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/byok)、[runtime preparation](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/bundled-cli)
- [VS Codeの互換性の制約](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference)
- SDKの公開request-handler APIを、ローカルで確認して実行した。
