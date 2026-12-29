# Q01 Azureエージェント基盤：機能と適合性を分ける

[English](./Q01_azure_agent_platform.md) | 日本語

**問い：** AIエージェントをAzureのどこで動かすべきか。また、製品が提供されていることから、この案件への適合について何が言えるか。

**結論：** MVPの案では、自前のエージェントのコードをContainer AppsとJobsで動かす。hosted agentsは、各行の境界の中で動かすことを条件に、代替として残す。一般提供（GA）であること、対応リージョンに載っていること、価格が公開されていることは、この案件で動くことも適合することも示さない。処理場所、保存、認可、モデルの品質は、それぞれ別に確かめる必要がある。

**状態：** 2026-11-02時点。確認した範囲は以下の出典に限る。以前のノートR05は失われており、根拠にしていない。共通の状態と限界：[ドキュメント索引](../README.ja.md#表記と限界)。

## 出典と確認範囲

最初の4件は2026-11-02に読んだ。最後の2件は旧費用計算から引き継いだ価格の参照先で、メーターは今回取得し直していない。

| ID | 一次資料・確認日 | 確認した論点 |
| --- | --- | --- |
| Q01-S001 | [Agent Serviceの制限・リージョン](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/limits-quotas-regions)、2026-11-02 | Agent ServiceはGAだが、一部の機能はまだプレビューである。Agentsの列は、Japan EastもJapan WestもYesとなっている。個別のモデルや機能の利用条件は別にある |
| Q01-V01 | [Hosted agents](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agents)、2026-11-02 | コンテナー、ID、セッションの隔離、状態はプラットフォームが管理する。接続先でのデータの扱いと、それを検証する利用者の責任は残る |
| Q01-V02 | [Deployment types](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/deployment-types)、2026-11-02 | StandardとRegional Provisionedは、指定したgeographyの中で処理する。GlobalとData Zoneでは処理の境界が異なる |
| Q01-V03 | [Data privacy](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/openai/data-privacy)、2026-11-02 | プロンプト、アップロード、状態を持つAPIによる保存は、個別に扱われる。モデル提供者の学習に使われないという約束は、国内処理の証明にはならない |
| Q01-S002 | Azure Retail Prices APIのFoundry Agentsメーター | 価格の旧参照先。[Q08](./Q08_pricing_cost_inputs.ja.md)の入力に使った。メーターは今回取得し直していない |
| Q01-S003 | 同APIのAzure OpenAIとContent Safetyのメーター | 価格の旧参照先。Q08の入力に使った。メーターは今回取得し直していない |

価格が公開されていても、必要な地域とSKUで調達できるとは限らない。

## 設計への適用

**推奨するMVPと代替案。** このノートを書いた時点で、[PRD](../prd.ja.md)はAgent FrameworkのコードをContainer AppsとJobsに置く案を示していた。SDKの互換性と具体的な版は未検証だった。その後、PRDはAgent FrameworkをCopilot SDKに置き換えた（[ADR-I10](../adr/ADR-I10_shared-copilot-sdk-harness.ja.md)）。代替案は、hosted agentsを各行の境界の中で使うことである。中央に集めるかどうかと、マネージドサービスを使うかどうかは、別の判断である。

どのホストを選んでも、次の4点は個別に検討する。

- **隔離。** 同じサービスの中でセッションを隔離しても、行ごとの認可、行ごとの保存先、モデルの処理場所は保証されない。
- **承認。** 業務の承認には、状態を保存するだけでは足りない。承認の一貫性、失効、冪等性、監査は別に設計する。
- **場所。** Azureのgeographyが法的な国境と一致するかを確かめる。評価器、安全機能、ログ、バックアップも対象に含める。
- **品質。** Regional PTUは容量の確保と課金の方式であり、高品質なモデルを意味しない。品質は、モデルの版と評価結果で判断する。

**モデルの比べ方。** AIを使わない構成と、適合する2つのモデル候補を、同じテスト集合で比べる。遅延と費用を比べるのは、[検証計画](../validation.ja.md)が定める安全と品質のハードゲートを通過した候補だけとする。通過しなければ、比較は未完了と記録する。

## まだ分かっていないこと

次の項目は、PRDの未確認事項F-02とF-03で確定させる。

- モデルのIDと版、評価器、API、SKU
- 利用国、契約、レート制限
- 退役日と後継モデル
- 使用量と単価

検証していない古いGA日や退役日、「小型モデルで十分」という主張を根拠にモデルを選ばない。
