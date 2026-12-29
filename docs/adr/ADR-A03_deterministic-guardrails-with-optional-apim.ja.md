# ADR-A03 権限と判定を決定論で強制し、APIM等は必要性で追加する

[English](./ADR-A03_deterministic-guardrails-with-optional-apim.md) | 日本語

| 項目 | 内容 |
| --- | --- |
| 状態 | 制御原則を設計採用。APIMは条件付き拡張で、オプトインのIaCとして用意済み |
| 初版／改訂 | 2026-10-27／2026-11-06 |

## 背景と選択肢

AIエージェントが権限を越えないように、何かで止める必要がある。次の3つの方法を比べた。

- プロンプトだけで禁止する。
- 製品の安全機能だけに頼る。
- 型付きAPIに、ID、通信、状態の検証を組み合わせる。

## 決定

3つ目の方法を採る。サービス側がすべての要求を検証する。対象は、認証済みのスコープ、許可されたツール、引数と出力のスキーマ、SimPermit（訓練の許可証）、対象版、予算、反復の上限である。エージェントには、オラクルへの書込権も、本番の資格情報も与えない。

API Management（APIM）やContent Safetyは、入口の一本化、流量の制御、追加の検査が必要になった場合にだけ加える。

## 結果と検証

任意のシェルコマンドを実行したり、任意のネットワークへ接続したりするツールは置かない。試験では、注入された指示、偽装したID、外部を参照するXML、オラクルの変更、機密の混入、予算の超過を、サービスが拒否することを確かめる。

それでも2つの限界が残る。分類器の検知率は100%ではない。また、すべての否定試験に合格しても、未知の攻撃に耐えられることの証明にはならない。

## 再評価・根拠

APIの数、経路、負荷が増えたら、ゲートウェイを比較する。プレビューか一般提供（GA）かだけでは決めない。

根拠：[PRD14.4](../prd.ja.md)、[Q01](../research/Q01_azure_agent_platform.ja.md)。

**2026-11-06の再評価。** 統制の点検で、モデルへの入口を1つにするよう求められた。判断は変えない。ゲートウェイはモデルとの通信を見るが、ツールの呼び出しは見ない。そのため、プロセス内の統制を引き続き主とする。ツールの呼び出しは[ADR-I07](./ADR-I07_opt-in-runtime-policy-as-code.ja.md)が扱う。

ゲートウェイは、オプトインのTerraformとして`infra/ai_gateway.tf`に用意した。まず`AI_GATEWAY=apim`を設定し、プライベートエンドポイントができたら`apim-private`に変える。動作は次のとおりである。

- APIM StandardV2を使う。送信はVNetを経由し、受信はプライベートにする。
- Entraトークンは、プラットフォームのマネージドIDからだけ受け付ける。モデルは、ゲートウェイ自身のIDで呼び出す。
- クライアントごとにトークンを制限し（`llm-token-limit`）、使用量を記録する（`llm-emit-token-metric`）。要求と応答の本文はログに残さない。

これとは別に、`DEFENDER_FOR_AI=on`を設定すると、サブスクリプション全体でDefender for AIプランが有効になる。

どちらも配置しておらず、測定もしていない。`terraform validate`とtflintは通る。ゲートウェイにContent Safetyは含まれない。

再評価の根拠：[APIMのAIゲートウェイ機能](https://learn.microsoft.com/en-us/azure/api-management/genai-gateway-capabilities)、[APIMの受信プライベートエンドポイント](https://learn.microsoft.com/en-us/azure/api-management/private-endpoint)、[Defender for AIの脅威保護](https://learn.microsoft.com/en-us/azure/defender-for-cloud/ai-threat-protection)。
