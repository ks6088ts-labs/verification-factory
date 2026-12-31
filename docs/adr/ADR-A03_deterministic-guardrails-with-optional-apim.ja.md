# ADR-A03 権限と判定は決定論的に強制し、APIMなどは必要に応じて追加する

[English](./ADR-A03_deterministic-guardrails-with-optional-apim.md) | 日本語

| 項目 | 内容 |
| --- | --- |
| 状態 | 制御原則を設計採用。APIMは条件付き拡張で、オプトインのIaCとして用意済み |
| 初版／改訂 | 2026-10-27／2026-11-06 |

## 背景と選択肢

AIエージェントが権限を越えないようにする仕組みとして、次の3つの方法を比較しました。

- プロンプトの指示だけで禁止する。
- 製品の安全機能だけに頼る。
- 型付きAPIに、ID、通信、状態の検証を組み合わせる。

## 決定

3つ目の方法を採用し、サービス側ですべての要求を検証します。検証する項目は、認証済みのスコープ、許可されたツール、引数と出力のスキーマ、SimPermit（訓練の許可証）、対象の版、予算、反復回数の上限です。エージェントには、オラクルへの書き込み権限も本番の資格情報も与えません。

API Management（APIM）やContent Safetyを加えるのは、入口の一本化、流量の制御、追加の検査が必要になった場合に限ります。

## 結果と検証

任意のシェルコマンドを実行したり、任意のネットワークに接続したりできるツールは用意しません。試験では、注入された指示、偽装したID、外部を参照するXML、オラクルの変更、機密情報の混入、予算の超過を、サービスが拒否することを確かめます。

それでも限界は2つ残ります。分類器の検知率は100%ではなく、不正な操作を拒否する試験にすべて合格しても、未知の攻撃に耐えられる証明にはなりません。

## 再評価の条件と根拠

APIの数、経路、負荷が増えた場合は、ゲートウェイ製品を比較します。プレビューか一般提供（GA）かだけで結論を出すことはしません。

根拠：[PRD14.4](../prd.ja.md)、[Q01](../research/Q01_azure_agent_platform.ja.md)。

2026-11-06に再評価を行いました。統制の点検で、モデルへの通信の入口を1つにするよう求められたためです。ゲートウェイから見えるのはモデルとの通信だけで、ツールの呼び出しは見えません。そのため判断は変えず、引き続きプロセス内の統制を主とします。ツールの呼び出しは[ADR-I07](./ADR-I07_opt-in-runtime-policy-as-code.ja.md)で扱います。

ゲートウェイは、オプトインのTerraformとして`infra/ai_gateway.tf`に用意しています。最初に`AI_GATEWAY=apim`を設定し、プライベートエンドポイントができた後で`apim-private`に変更します。動作は次のとおりです。

- APIM StandardV2を使い、送信はVNet経由、受信はプライベート接続とします。
- Entraトークンは、プラットフォームのマネージドIDからのものだけを受け付けます。モデルの呼び出しにはゲートウェイ自身のIDを使います。
- クライアントごとにトークン数を制限し（`llm-token-limit`）、使用量を記録します（`llm-emit-token-metric`）。要求と応答の本文はログに残しません。

このほか、`DEFENDER_FOR_AI=on`を設定すると、サブスクリプション全体でDefender for AIプランが有効になります。

どちらも未配置で、測定もしていません。`terraform validate`とtflintには合格しています。なお、このゲートウェイにContent Safetyは含まれません。

再評価の根拠：[APIMのAIゲートウェイ機能](https://learn.microsoft.com/en-us/azure/api-management/genai-gateway-capabilities)、[APIMの受信プライベートエンドポイント](https://learn.microsoft.com/en-us/azure/api-management/private-endpoint)、[Defender for AIの脅威保護](https://learn.microsoft.com/en-us/azure/defender-for-cloud/ai-threat-protection)。
