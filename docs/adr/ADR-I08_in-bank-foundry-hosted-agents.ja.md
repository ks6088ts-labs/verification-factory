# ADR-I08 A1・A2・A5を行内のFoundryホステッドエージェントとして実行し（オプトイン）、ワーカーを検証者とする

[English](./ADR-I08_in-bank-foundry-hosted-agents.md) | 日本語

| 項目 | 内容 |
| --- | --- |
| 状態 | 設計採用。ローカルでオプトインとして実装（`AGENT_HOST=foundry-hosted`、既定は無効）。Azureには未配置 |
| 初版／改訂 | 2026-11-07 / 2026-11-24 |
| 関連 | PRD 14.1.2、14.1.6、14.4。[ADR-A01](./ADR-A01_reject-centralized-hosted-agents.ja.md)（一部置き換え）、[ADR-I02](./ADR-I02_sql-persisted-state-graph-and-role-agents.ja.md)、[ADR-I04](./ADR-I04_isolate-oracle-image-identity-auth.ja.md)、[ADR-I07](./ADR-I07_opt-in-runtime-policy-as-code.ja.md) |

AIエージェントをどこで動かすかを決める技術者のための記録である。オプションとして、A1（理解）、A2（変換テスト）、A5（証拠の下書き）の3つを、銀行自身のMicrosoft Foundryプロジェクトで、それぞれ固有のIDを持たせて動かせる。エージェントが返すのは下書きだけである。銀行のワーカーがすべての下書きを検証し、状態、鍵、判定を持ち続ける。この機能は既定で無効であり、Azureには配置していない。

## 背景と選択肢

MVPでは、エージェントのA1、A2、A3、A5がワーカーのIDを共有する。そのIDは、署名鍵、Blobへの書き込みロール、状態データベースへのアクセスも持つ。

マスタークラス「Agentic Governance in AI」（2026-11-03）は、これより多くを求めた。エージェントごとのID、所有者、スポンサーに加え、レジストリ、系譜、最小権限である。

Foundryのホステッドエージェントは、2026-11-07に確認した。Japan EastとJapan Westで一般提供（GA）されている。各エージェントは、固有のEntra IDとエンドポイント、VMで分離したセッション、VNetへ注入される送信経路、OpenTelemetryを持つ。Python向けのAgent Framework連携はプレリリースである。

| 選択肢 | 判断 |
| --- | --- |
| 全エージェントをワーカー内に置く（現状） | 既定の配置。最も単純だが、エージェントに固有のIDがない（旧測定はSDK移行前のもの） |
| 5つを連合の1プロジェクトに置く | 改めて不採用（ADR-A01）。銀行の詳細が銀行の外へ出る（HG-LOCAL/SHARE） |
| A3とA4を含む全役割をホストする | 不採用。A3（訓練）は、SimPermit（訓練の許可証）を再確認するコードと一緒に置く。A4（監視）は連合のモニターで動き、共有してよい事実を扱う |
| **A1・A2・A5を銀行ごとのFoundryプロジェクトに置き、ワーカーが調整と検証を担う（採用、オプトイン）** | 状態、鍵、承認、判定を動かさずに、エージェントが固有のIDとサンドボックスを得る |
| Foundryのプロンプトエージェント | 不採用。憲章、予算、ツール、ポリシーは、両方のホストが共有するコードである（I10） |

## 決定

[共通の不変条件](./README.ja.md#共通の不変条件)に、配置、ID、下書きの検証を加える。

**配置。** `AGENT_HOST=foundry-hosted`のとき、ワーカーは自身のIDで自行のホステッドエージェントを呼ぶ。このIDは、そのプロジェクトだけに`Azure AI User`を持つ。基準線の実行では、ホステッドエージェントを呼ばない。

**ワーカーがすべての下書きを検証する。** ホストは同じガードで動き、下書きを返す。ワーカーは次のように確かめる。

- **A1。** 引用を、ワーカー自身の索引で確認し直す。ホストが送った状態は無視する。
- **A2。** すべての計画を、ワーカーのIDのもとで自行のオラクルが再実行し、判定する。不一致は数えて警報を出し、ワーカー側の判定を残す。
- **A5。** 参照と数値を、実行の事実と照合する。
- **署名。** 署名するのはワーカーだけである。

**ワーカーは安全側に停止する。** ホストは、実行、銀行、役割、プロンプト、ダイジェスト、ツール、使用量をそのまま返送する。すべてが一致し、予算内に収まらなければならない。ホストの返答を拒否した場合や、ホストに到達できない場合は、`HostedAgentFailed`とする。その呼び出しのために確保した予算は、確保したままにする。返信が失われると、使用量がゼロだったことを証明できないためである。決定論の検査は続ける。

**ホストは、登録のない呼び出しを拒否する。** モデルのクライアントを作る前に、次のものを拒否する。

- 他の銀行や役割、およびA3とA4
- 一致しないプロンプト、ダイジェスト、モデル、ツール
- A2では、内容が異なるキット

**ID。** 各エージェントは固有のEntra IDを持つ。3つとも、国内のアカウントに対する`Cognitive Services OpenAI User`を持つ。自行のオラクルを呼べるのはA2だけである。どのエージェントも、承認はできず、署名鍵、ストレージ、SQLへのアクセスも持てない。

**レジストリと系譜。** `governance.py`は、各エージェントの所有者、スポンサー、ホスト、ID、データの境界とアクセス、リスク区分、ライフサイクルを記録する。`factory governance export`は、内容を含まない写しを書き出す。正本はコードのままである。`traceparent`が、ホスト側のトレースを行内の非公開トレースにつなぐ。

**インフラ（オプトイン）。**

- 銀行ごとに、1つのFoundryプロジェクトと上記のロールを置く。エージェントの送信には、インターネットを拒否するNSGの下の専用サブネットを使う。
- `hosted`イメージターゲットは、ポート8088で`/readiness`と`/invocations`を提供する。正解カタログは含まない。
- azdテンプレートは`infra/hosted-agents/azure.yaml`である（[デプロイガイド](../../infra/DEPLOY.ja.md#53-オプトイン機能の追加手順)）。
- 公式のinvocationsアダプターは任意とし、ロックファイルには入れない。共有の`wrapt`パッケージをダウングレードするためである。

## 結果と検証

[ADR-I10](./ADR-I10_shared-copilot-sdk-harness.ja.md)により、両方のホストで同じSDKランナーが動く。両方のイメージを一緒に更新する。

[test_hosted](../../tests/test_hosted.py)と[test_governance](../../tests/test_governance.py)は、ASGIエミュレーターに対し、ホスト経路をHTTPで実行する。次の点を確かめる。

- 想定した役割が呼ばれる。
- 状態を確認し直し、反転させた判定を覆す。
- 憲章の範囲を外れた結果を拒否する。
- ホストが止まっていれば呼び出しは安全側に失敗し、必須スイートは続けて実行される。
- モデルのクライアントを作る前に拒否する。

**利点。** エージェントごとにIDと最小権限を持てる。セッションはVMで分離される。スケーリングと可観測性はプラットフォームが提供する。

**負担。** 呼び出しごとにネットワークを越え、それを記録する。A2の作業は二度行う。配置の経路がTerraformと`azd ai agent`の2つになる。SDKの一部がプレリリースである。

**Azureで未実証の点。**

- 配置、呼び出し、遅延、費用。
- azd拡張が受け付けるInvocationsの版。
- 注入したサブネットのエージェントが、Container AppsのDNSで内部のオラクルを名前解決できるか。
- セッション状態（`$HOME`、状態ストア）の保存場所。国内処理のゲートであるHG-RESについては、確認するまでUnknownである。

## 再評価・根拠

- **既定にする条件。** 先にAzure上の実行で、発見がプロセス内と同等以上であり、再実行の不一致がゼロであることを示す。遅延、費用、HG-RESに関わるセッション状態の所在も明らかにする。
- **撤回する条件。** 銀行のリージョンでネットワーク注入を使えない場合、またはセッションデータが国外に出る場合は撤回する。
- **エージェントの台帳。** 連合が台帳を必要とするときに、Foundry Control PlaneとAgent 365を再検討する。

根拠（2026-11-07確認）：

- [What are hosted agents?](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents)（GA、分離、ID、リージョン、プライベートネットワーク）
- [Hosted agent runtime contract](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agent-contract)
- [Foundry hosted agents with Agent Framework](https://learn.microsoft.com/agent-framework/hosting/foundry-hosted-agent)
- [azure.yaml reference for hosted agents](https://learn.microsoft.com/azure/foundry/agents/concepts/azure-yaml-reference)
- [Microsoft Entra Agent ID](https://learn.microsoft.com/entra/agent-id/what-is-microsoft-entra-agent-id)
- [Foundry Control Plane](https://learn.microsoft.com/azure/foundry/control-plane/overview)
