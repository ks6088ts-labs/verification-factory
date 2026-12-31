# ADR-I10 設定で制御するCopilot SDKハーネスを、複数の実行環境で共用する

[English](./ADR-I10_shared-copilot-sdk-harness.md) | 日本語

| 項目 | 内容 |
| --- | --- |
| 状態 | 設計採用。ワーカーは2026-12-12に既定の設定でAzureで動作。IDEからの利用とホステッド実行はローカルのみ |
| 初版／改訂 | 2026-11-24 |
| 関連 | PRD 14.1.2、14.1.6、US-09、US-19、US-21、NFR-12、NFR-14、ADR-I02、I07、I08 |

AIエージェントの設定や実行環境の更新を担当する技術者に向けて、共通ハーネスの仕組みを説明します。すべてのエージェントはGitHub Copilot SDK上で動き、共通のハーネスが権限と予算を強制します。会社ごとのプロンプト、ツール、モデル、上限は、Pythonのコードではなく、レビュー済みの設定ファイルで定めます。正式な実行はIDEやコマンドラインからも開始できますが、そこでの会話は下書きとしてしか扱いません。

## 背景と選択肢

従来は、プロンプト、ツール、モデル、予算が、PythonのコードとAgent Frameworkに結び付いていました。そのため、会社に合わせて調整するにはコードの変更が必要でした。同じ文章をIDEにコピーしても、制限を強制する仕組みまでは引き継がれません。

| 選択肢 | 判断 |
| --- | --- |
| Markdownの文字列を使い、IDE用とアプリ用のループを別々に持つ | 不採用。文章を共用しても、権限、予算、検証は共用されない |
| MCPの背後にAgent Frameworkを置く | 実現は可能だが不採用。Copilot SDKを唯一の基盤とする方針に合わない |
| IDEのネイティブなエージェントが正式な実行を証明する | 不採用。すべての制約が引き継がれるわけではなく、会話は判定の代わりにならない |
| **Copilot SDK＋レビュー済みの設定バンドル＋共通のガード付きランナー** | 採用。IDEとCLIは正式な実行のための同じサービスを呼び出し、IDEの会話は下書きのままとする |
| SDK v2が既定とする、ネイティブなプロセス内の実行環境 | 不採用。ネイティブコードのクラッシュでアプリが停止するおそれがある。HOME、環境、作業ディレクトリをクライアントごとに分ける必要もある |

## 決定

[共通の不変条件](./README.ja.md#共通の不変条件)を適用します。ポリシーの結果の種類や、ポリシーを既定で無効にする規則も同様です。準備、固定した版、移行については、[エージェントハーネスのガイド](../agent-harness.ja.md)で説明しています。

役割への指示、Skills、会社のプロファイルは、`.github/agents`、`.github/skills`、`.github/harness`に置きます。厳格なリゾルバーが、既定のプロファイル1つと会社のプロファイル1つを適用します。個人の設定は使わず、設定に含まれるコードも実行しません。

`microsoft-copilot-sdk`は2.0.1、実行環境は1.0.114に固定し、実行環境はチェックサムで検証します。実行環境は、stdioで通信する管理された子プロセスとして、empty modeで動かします。別の通信方式へ切り替えることはありません。CAPIは無効にするため、銀行のモデルを呼び出せるのは、ホストのガード付き接続だけです。

予算の管理は`CopilotRequestHandler`が担います。要求の受け付け、永続的な予約の保存、推論の制限、使用量と出力の確認を行います。SDKのコールバックだけでは、予算の正本にはなりません。

設定バンドルとダイジェストは、実行を作成した時点で固定します。再開した実行では、保存済みのバンドルを使います。

IDEから使う`factory-run`は、範囲を限定したMCPツールを利用します。APIは、実行を作成する前に、バンドルのダイジェストが期待値と一致するかを確認します。ブリッジから、許可証の発行、署名、承認、証拠の受理を行うことはできません。

ホストで動かすA1、A2、A5（理解、変換試験、証拠の下書き）は、引き続きオプトインとします。通信には、バンドルと機能を検査するv2の契約を使います。ホスト側の使用量が不明な場合は、予約を保持します。

wheel、アプリのイメージ、hostedイメージには同じ設定を含めますが、オラクルの正解データは決して含めません。エンドポイント、ID、国に関するゲートは配置時に決める事項で、Skillにこれらを左右する権限はありません。

この判断により、I02で選んだAgent Frameworkと、I07で定めたミドルウェアの接続方法を置き換えます。両方の記録が定めるSQL、安全、ポリシーの意味は変えず、I08の境界も維持します。SDKを新しくしても、別の国での推論を承認したことにはなりません。開発用のCopilotセッションが銀行の証拠になることもありません。

## 結果と検証

テストの内容は次のとおりです。

- 2つの合成会社を使い、プロファイルを変えるだけで、プロンプト、Skills、モデル、ツール、上限が変わることを確認する。
- 台本どおりに応答するモデルプロバイダーを使い、オフラインでテストする。対象は、SDK、永続化、ホステッド実行、MCP、チェックアウトの外にインストールしたwheel。
- 以上のテストで、ガード、使用量、取り消し、スナップショット、冪等性、繰り返しの検証を確かめる。
- Makefileのゲートも適用する。

互換性のない変更があります。Agent Frameworkと調整用の環境変数はなくなり、ホストとの契約とSDKはどちらもv2になりました。スナップショットに互換性がない実行や、スナップショットがない実行は再開できません。イメージと固定した版は、一緒に更新してください。v1との互換層は設けていません。既存のデータと署名済みの証拠は変更しません。

負担としては、版の合った実行環境を配布する必要があることが挙げられます。また、1回の応答でトークンの予算を超える場合があります。使用量が不確かなときに記録される値は、安全側に見積もった予約量であり、課金額ではありません。

この実行環境での推論と品質は、2026-12-12にAzureで測定しました。A2の発見率は下がり、gpt-4.1-miniを使うA1の再現率は0.067まで落ちています（ADR-I03）。11月の証拠は、この実行環境を対象にしたものではありません。

低下の原因、負荷をかけたときのオーバーヘッド、ほかのOSでの動作、顧客の受け入れは、いずれも未実証です。

## 再評価の条件と根拠

次のいずれかに該当する場合は、強制と分離のテストをやり直します。

- SDKまたは実行環境を更新する。
- コールバックまたはwire APIが変わる。
- 役割またはツールを追加する。
- IDEのネイティブなエージェントの権限を増やす。

ハードゲートに失敗した場合に、非同期でベストエフォートの停止へ置き換えることは決してしません。

根拠：

- [SDK 2.0.1 release](https://github.com/microsoft/copilot-sdk/releases/tag/v2.0.1)、[Python distribution](https://pypi.org/project/microsoft-copilot-sdk/2.0.1/)、[SDK v2移行ガイド](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/v2-breaking-changes.md)、[プロセス内ホスティングの制約](https://github.com/microsoft/copilot-sdk/blob/v2.0.1/docs/setup/in-process-runtime.md)
- [SDK custom agents](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/custom-agents)、[Skills](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/skills)、[discovery](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/customization-locations)、[Empty mode／isolation](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/multi-tenancy)、[usage](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/usage-and-billing)、[credits limits](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/session-limits)、[BYOK](https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/byok)、[runtime preparation](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/bundled-cli)
- [VS Codeの互換性の制約](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference)
- SDKの公開request-handler API（ローカルで内容を確認し、実行）
