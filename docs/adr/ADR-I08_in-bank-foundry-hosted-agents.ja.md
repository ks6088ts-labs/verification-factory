# ADR-I08 A1・A2・A5を銀行内のFoundryホステッドエージェントとして動かし（オプトイン）、出力はワーカーが検証する

[English](./ADR-I08_in-bank-foundry-hosted-agents.md) | 日本語

| 項目 | 内容 |
| --- | --- |
| 状態 | 設計採用。オプトイン（`AGENT_HOST=foundry-hosted`、既定は無効）としてローカルで実装済み。Azureには未配置 |
| 初版／改訂 | 2026-11-07 / 2026-11-24 |
| 関連 | PRD 14.1.2、14.1.6、14.4。[ADR-A01](./ADR-A01_reject-centralized-hosted-agents.ja.md)（一部置き換え）、[ADR-I02](./ADR-I02_sql-persisted-state-graph-and-role-agents.ja.md)、[ADR-I04](./ADR-I04_isolate-oracle-image-identity-auth.ja.md)、[ADR-I07](./ADR-I07_opt-in-runtime-policy-as-code.ja.md) |

AIエージェントの実行場所を決める技術者に向けて、銀行内のホステッドエージェントを使う構成を説明します。A1（理解）、A2（変換試験）、A5（証拠の下書き）の3つは、オプションとして、銀行自身のMicrosoft Foundryプロジェクトで、それぞれ固有のIDを使って動かせます。エージェントが返すのは下書きだけです。銀行のワーカーがすべての下書きを検証し、状態、鍵、判定も引き続き管理します。この機能は既定で無効で、Azureには配置していません。

## 背景と選択肢

MVPでは、エージェントのA1、A2、A3、A5がワーカーのIDを共有しています。このIDには、署名鍵、Blobへの書き込みロール、状態データベースへのアクセスも割り当てられています。

一方、マスタークラス「Agentic Governance in AI」（2026-11-03）では、より厳しい統制が求められました。エージェントごとのID、所有者、スポンサーに加え、レジストリ、系譜、最小権限です。

Foundryのホステッドエージェントについて2026-11-07に確認したところ、Japan EastとJapan Westで一般提供（GA）されていました。各エージェントには、固有のEntra IDとエンドポイント、VMで分離されたセッション、VNetに注入される送信経路、OpenTelemetryが用意されます。Python向けのAgent Framework連携はプレリリースです。

| 選択肢 | 判断 |
| --- | --- |
| 全エージェントをワーカー内に置く（現状） | 既定の配置。最も単純だが、エージェントに固有のIDがない（旧測定はSDK移行前のもの） |
| 5つすべてを連合の1つのプロジェクトに置く | 改めて不採用（ADR-A01）。銀行の詳細情報が銀行の外へ出る（HG-LOCAL/SHARE） |
| A3とA4を含む全役割をホストする | 不採用。A3（訓練）は、SimPermit（訓練の許可証）を再確認するコードと同じ場所に置く。A4（監視）は連合のモニターで動き、共有してよい事実を扱う |
| **A1・A2・A5を銀行ごとのFoundryプロジェクトに置き、ワーカーが調整と検証を担う（採用、オプトイン）** | 状態、鍵、承認、判定の置き場所を変えずに、エージェントに固有のIDとサンドボックスを用意できる |
| Foundryのプロンプトエージェント | 不採用。憲章、予算、ツール、ポリシーは、両方のホストが共有するコードである（I10） |

## 決定

[共通の不変条件](./README.ja.md#共通の不変条件)に加えて、配置、ID、下書きの検証方法を定めます。

`AGENT_HOST=foundry-hosted`を設定すると、ワーカーは自身のIDを使って、同じ銀行のホステッドエージェントを呼び出します。このIDには、対象のプロジェクトに限って`Azure AI User`を付与します。基準線の実行では、ホステッドエージェントを呼び出しません。

ホストは同じガードを使って動き、下書きを返します。ワーカーはすべての下書きを次のように検証します。

- A1：引用を、ワーカー自身の索引で確認し直す。ホストが送った状態は無視する。
- A2：同じ銀行のオラクルが、ワーカーのIDのもとですべての計画を再実行し、判定する。不一致は件数を数えてアラートを出し、ワーカー側の判定を残す。
- A5：参照と数値を、実行の事実と照合する。
- 署名：ワーカーだけが行う。

問題があれば、ワーカーは安全側に停止します。ホストは、実行、銀行、役割、プロンプト、ダイジェスト、ツール、使用量をそのまま返し、すべてが一致して予算内に収まっていなければなりません。ホストの返答を拒否した場合や、ホストに到達できない場合は、`HostedAgentFailed`とします。呼び出しのために予約した予算は、解放しません。返信が失われると、使用量がゼロだったことを証明できないためです。決定論的な検査は、そのまま続けます。

ホストは、登録されていない呼び出しを、モデルのクライアントを作成する前に拒否します。対象は次のとおりです。

- ほかの銀行や役割、およびA3とA4
- 一致しないプロンプト、ダイジェスト、モデル、ツール
- A2では、内容が異なるキット

各エージェントには固有のEntra IDを割り当て、3つとも、国内のアカウントに対する`Cognitive Services OpenAI User`を付与します。自分の銀行のオラクルを呼び出せるのはA2だけです。どのエージェントにも、承認の権限や、署名鍵、ストレージ、SQLへのアクセスは与えません。

レジストリとして、`governance.py`に各エージェントの所有者、スポンサー、ホスト、ID、データの境界とアクセス、リスク区分、ライフサイクルを記録します。`factory governance export`を実行すると、内容を含まない写しを書き出せますが、正本はコードのままです。系譜については、`traceparent`を使って、ホスト側のトレースを銀行内の非公開トレースに関連付けます。

オプトインのインフラは次の構成です。

- 銀行ごとに、1つのFoundryプロジェクトと上記のロールを用意します。エージェントからの送信には、インターネット接続を拒否するNSGを適用した専用サブネットを使います。
- `hosted`イメージターゲットは、ポート8088で`/readiness`と`/invocations`を提供します。正解カタログは含みません。
- azdテンプレートは`infra/hosted-agents/azure.yaml`です（[デプロイガイド](../../infra/DEPLOY.ja.md#53-オプトイン機能の追加手順)）。
- 公式のinvocationsアダプターは任意とし、ロックファイルには含めません。共有の`wrapt`パッケージがダウングレードされるためです。

## 結果と検証

[ADR-I10](./ADR-I10_shared-copilot-sdk-harness.ja.md)により、どちらのホストでも同じSDKランナーを使います。更新するときは、両方のイメージを一緒に更新してください。

[test_hosted](../../tests/test_hosted.py)と[test_governance](../../tests/test_governance.py)では、ASGIエミュレーターに対してホスト経由の処理をHTTPで実行し、次の点を確かめています。

- 想定した役割が呼び出される。
- 状態を確認し直し、反転した判定を覆す。
- 憲章の範囲を外れた結果を拒否する。
- ホストが停止していれば呼び出しは安全側に失敗し、必須スイートはそのまま実行される。
- モデルのクライアントを作成する前に拒否する。

この構成の利点は、エージェントごとにIDと最小権限を設定でき、セッションがVMで分離されることです。スケーリングと可観測性はプラットフォームが提供します。

その代わり、呼び出しのたびにネットワークの経由が1回増えます（この経由は記録されます）。A2の作業は二重に行うことになり、配置の経路もTerraformと`azd ai agent`の2つに分かれます。SDKの一部がプレリリースである点も負担です。

次の点は、Azureで未実証です。

- 配置、呼び出し、遅延、費用。
- azd拡張が受け付けるInvocationsの版。
- 注入したサブネットのエージェントが、Container AppsのDNSで内部のオラクルを名前解決できるか。
- セッション状態（`$HOME`、状態ストア）の保存場所。確認できるまで、国内処理のゲートであるHG-RESについてはUnknownとする。

## 再評価の条件と根拠

- 既定にするには、発見率がプロセス内で動かす場合と同等以上で、再実行での不一致がゼロであることを、先にAzure上の実行で示す必要があります。遅延、費用、HG-RESに関わるセッション状態の保存場所も明らかにしなければなりません。
- 銀行のリージョンでネットワーク注入を使えない場合や、セッションデータが国外に出る場合は、このオプションを撤回します。
- 連合でエージェントの台帳が必要になったときは、Foundry Control PlaneとAgent 365を再検討します。

根拠（2026-11-07確認）：

- [What are hosted agents?](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents)（GA、分離、ID、リージョン、プライベートネットワーク）
- [Hosted agent runtime contract](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agent-contract)
- [Foundry hosted agents with Agent Framework](https://learn.microsoft.com/agent-framework/hosting/foundry-hosted-agent)
- [azure.yaml reference for hosted agents](https://learn.microsoft.com/azure/foundry/agents/concepts/azure-yaml-reference)
- [Microsoft Entra Agent ID](https://learn.microsoft.com/entra/agent-id/what-is-microsoft-entra-agent-id)
- [Foundry Control Plane](https://learn.microsoft.com/azure/foundry/control-plane/overview)
