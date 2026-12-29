# ADR-I09 訓練と変換候補の実行をAzure Container Appsサンドボックスで隔離する（オプトイン、プレビュー）

[English](./ADR-I09_aca-sandboxes-for-drills-and-candidates.md) | 日本語

| 項目 | 内容 |
| --- | --- |
| 状態 | 条件付き拡張。ローカルでオプトインとして実装（`DRILL_HOST=aca-sandbox`、既定は無効）。プレビューのサービス。Azureには未配置 |
| 初版／改訂 | 2026-11-07 |
| 関連 | PRD US-10、US-11、14.1.6、14.4、HG-AUTH。[ADR-I02](./ADR-I02_sql-persisted-state-graph-and-role-agents.ja.md)、[ADR-I05](./ADR-I05_keys-and-trust-under-enforced-private-networking.ja.md)、[ADR-I08](./ADR-I08_in-bank-foundry-hosted-agents.ja.md) |

訓練と、信頼できない変換コードをどこで動かすかを決める技術者のための記録である。オプションとして、訓練ごと、または変換ケースのまとまりごとに、ネットワークにつながらない使い捨てのサンドボックスで実行できる。許可の確認、結果の判定、サンドボックスを削除した証拠の記録は、これまでどおりワーカーが行う。サンドボックスのサービスはプレビューである。この機能は既定で無効であり、Azureには配置していない。

## 背景と選択肢

現状より強い隔離が必要な作業が2つある。

- **訓練。** エージェントA3は、人が発行したSimPermit（訓練の許可証）の範囲で、自分で選んだ障害を注入する。自律度は「シミュレーション内に限る」L3である。
- **変換テスト。** エージェントA2は、信頼されていないコードである変換候補を、数百件のケースで実行する。

どちらもワーカーの中で動き、すぐ隣に状態データベース、署名鍵、ネットワークがある。「シミュレーション」といっても、`sim-*`というラベルと、環境の汚染を示すSQLのフラグがあるだけである。後始末をしたことを示す証拠もない。

Azure Container Apps（ACA）Sandboxes（`Microsoft.App/sandboxGroups`、プレビュー、API `2026-07-01`）は、OCIイメージから1秒未満で起動する、分離されたサンドボックスを提供する。送信は既定で拒否して検査し、ホストごとの規則と拒否の監査がある。スナップショットと削除もできる。

| 選択肢 | 判断 |
| --- | --- |
| ツイン（ゲートウェイの模擬）と変換候補をプロセス内で動かす（現状） | 既定。決定論的で、測定済みであり、プレビューに依存しない |
| Container Appsの動的セッション | 不採用。ライフサイクルをプールが管理し、サンドボックス単位の送信ポリシーも監査もない |
| 訓練ごとのContainer Apps Job | 可能。ただし送信はサブネット単位でしか制御できず、起動も遅い |
| Foundryホステッドエージェントのサンドボックス | 不適合。エージェントのコードを動かすためのものである。A3は、許可を検査するワーカーと一緒に置く（ADR-I08） |
| **訓練と変換バッチごとのACAサンドボックス（採用、オプトイン）** | 送信をすべて拒否し、後始末の証拠が残る、使い捨ての境界 |

## 決定

[共通の不変条件](./README.ja.md#共通の不変条件)を適用する。SimPermit、その失効、環境の汚染は、サンドボックスができる前にワーカーが検査する。オラクルはワーカーの中で判定する。

**境界。** `factory.sandbox`には実装が2つある。`LocalBoundary`は既定で、プロセス内で動く。`AcaSandboxBoundary`は`DRILL_HOST=aca-sandbox`のときに使う。訓練またはバッチごとに、固定したイメージから新しいサンドボックスを起動し、`factory sim drill`または`factory sim run-cases`を実行し、標準出力のJSONを読み、サンドボックスを削除する。必須スイートが1つのバッチになり、適応テストの計画もそれぞれ1つのバッチになる。

**サンドボックスの設定。** `default_action=Deny`と`traffic_inspection=Full`を使う。許可規則、ID、シークレット、ボリュームは持たせず、ラベルを付ける。シナリオは目録と照合し、引数は`shlex`で渡す。

**照合。** 決定論のツインも、ワーカーの中で各訓練を計算する。2つの結果が異なれば、訓練は不合格になる（`BOUNDARY_RESULT_MISMATCH`）。変換候補の観測は、件数と形がケースと一致しなければならない。

**安全側に停止する。**

- サンドボックスを作れない、または途中で失敗した場合、訓練は未実行とする（`SandboxUnavailable`、結果はIncomplete）。スイートの場合はIncompleteとする。決して合格にしない。
- サンドボックスを削除できない場合は、環境を汚染状態にする。レジリエンス責任者が後始末を確認するまで、訓練を止める。

**訓練ごとの証拠。** サンドボックスのID、ディスクイメージ、送信ポリシーのSHA-256、拒否した送信の件数、後始末の結果（`deleted`または`delete_failed`）を記録する。

**インフラ（オプトイン）。**

- 銀行ごとにサンドボックスグループを持つ。`Container Apps SandboxGroup Data Owner`を持つのは、その銀行のワーカーだけである。
- ディスクイメージは、アプリのイメージのダイジェストから作る。なければ事前確認が実行を止める（[デプロイガイド](../../infra/DEPLOY.ja.md#53-オプトイン機能の追加手順)）。
- プレビューのSDK`azure-containerapps-sandbox`は、任意の`sandbox` extraとする（`FACTORY_EXTRAS=sandbox`）。既定のイメージとCIには含まれない。

## 結果と検証

[test_sandbox](../../tests/test_sandbox.py)は、偽のバックエンドと実際の`factory sim` CLIを使う。次の点を確かめる。

- 判定と失敗件数が、プロセス内の実行と同じになる。
- イメージが固定され、送信がすべて拒否され、サンドボックスが削除される。
- 許可を先に確認する。
- サービスが使えないとIncompleteになり、環境が汚染されていると訓練が止まる。
- 改ざんを検出し、未知のシナリオを拒否する。

許可、失効、汚染された環境に関する既存の試験は、変更なしで合格する。

**利点。** 境界が実在し、ネットワークから隔離される。後始末が証拠に残る。信頼できないコードを、鍵と状態から離せる。

**負担。**

- サービスとSDKがプレビューである。
- 訓練またはバッチごとにサンドボックスが1つ要る。遅延と費用は測っていない。
- ワーカーが`management.<region>.azuredevcompute.io`に到達する必要がある。この宛先はNSGのサービスタグでは賄えない。FQDNに対応したファイアウォールか、文書化した例外が要る。

**Azureで未実証の点。** リージョンでの提供、遅延、費用、クォータ。データプレーンのメタデータの所在も未実証なので、国内処理のゲートであるHG-RESはUnknownである。

## 再評価・根拠

- **既定にする条件。** 3つの条件をすべて満たす必要がある。銀行のリージョンで一般提供（GA）されること、データプレーンの所在がHG-RESを満たすこと、Azure上の実行で許容できる遅延と費用のもとに同等の結果が出ることである。
- **将来、ツインが外部のレールのインターフェースを必要とする場合。** 狭い許可規則を加える。既定の拒否は決して解除しない。

根拠（2026-11-07確認）：

- [Azure Container Apps Sandboxes overview](https://learn.microsoft.com/azure/container-apps/sandboxes-overview)
- [Egress policies](https://learn.microsoft.com/azure/container-apps/sandboxes-egress-policies)
- [Get started](https://learn.microsoft.com/azure/container-apps/sandboxes-get-started)
- [Microsoft.App/sandboxGroups template reference](https://learn.microsoft.com/azure/templates/microsoft.app/sandboxgroups)
- SDK `azure-containerapps-sandbox` 0.1.0b4（プレビュー、ローカルで確認）
