# Q04 ローコード、承認、文書の保持

[English](./Q04_m365_copilot_studio_purview.md) | 日本語

Microsoft 365、Copilot Studio、Teams、PurviewをMVPに含めるべきか、また、人の判断の正本をどのシステムに置くべきかを検討したノートです。

結論として、いずれの製品もMVPには必須ではありません。MVPでは、中央のSQLを使った軽量なWeb UIの1か所に判断を記録します。製品を追加するのは、機能ごとにデータの処理場所を確認し、人の判断についてどのシステムを正本とするかを確認した後に限ります。

内容は2026-11-02時点のものです。共通の状態と限界は[ドキュメント索引](../README.ja.md#表記と限界)を参照してください。

## 出典と確認範囲

最初の3件は2026-11-02に読みました。Purviewの2件は旧調査参照で、再確認していません。

| ID | 一次資料 | 確認した範囲 |
| --- | --- | --- |
| Q04-S001 | [Power Platformの生成AIの処理場所](https://learn.microsoft.com/en-us/power-platform/admin/geographical-availability-copilot) | 2026-11-02。条件は、リージョン間のデータ移動、容量、機能によって異なる。日本の環境については、Azure OpenAIのホスト先が米国と記載されている |
| Q04-S007 | [Teams Approvalsの管理](https://learn.microsoft.com/en-us/microsoftteams/approval-admin) | 2026-11-02。承認は既定のDataverseに保存され、テンプレートへの回答はFormsにも保存される。復元と保持については採用時に確認する |
| Q04-V01 | [Pipelinesの承認・チェック](https://learn.microsoft.com/en-us/azure/devops/pipelines/process/approvals?view=azure-devops) | 2026-11-02。リソース管理者は、チェックを無効にしたり回避したりできる。操作した人は記録される |
| Q04-S009 | [Purview Audit](https://learn.microsoft.com/en-us/purview/audit-solutions-overview) | 旧調査参照。保持期間、対象範囲、ライセンスは再確認していない |
| Q04-S010 | [Records management](https://learn.microsoft.com/en-us/purview/records-management) | 旧調査参照。規制レコードなどの設定と、保持・削除の条件を採用時に確認する |

このほか、過去の価格の参照先が3件残っています。単価は今回取得し直していません。

- Q04-S004：[Copilot Studio pricing](https://www.microsoft.com/en-us/microsoft-365-copilot/pricing/copilot-studio)
- Q04-S005：[Retail Prices API](https://prices.azure.com/api/retail/prices)
- Q04-S006：[Agent 365](https://www.microsoft.com/en-us/microsoft-agent-365)

これらはQ08の過去の計算に使った入力です。現在の見積もりとして読んではなりません。

## 判断

判断ごとに正本を1つに定めることが、選定の決め手です。2つのシステムがどちらも承認できると、内容が食い違う可能性があります。

| 選択 | 現在の提案 | 理由と制約 |
| --- | --- | --- |
| MVPの承認 | 軽量なWeb UIと中央のSQL | 対象の版、有効期限、職務分離、失効を1つの正本で扱える |
| 実運用との統合 | ITサービス管理システム（ITSM）を正本とし、Pipelinesは検証ゲートとして使う | 両方が独立して判断できる状態にしない。障害、古い版、管理者による例外をテストする |
| Teams | 将来の通知チャネルと入口 | 機密情報を載せない。通知に失敗した場合は未達と表示する |
| Copilot Studio | 条件付きの代替案 | 外部の検証基盤と統合できる。プランナー、接続するモデル、コネクタ、記録の適合性は確認が必要 |
| SharePointとPurview | 保持または公開の業務で必要になった場合に追加 | 銀行の詳細情報を中央に複製しない。ラベルは、内容の妥当性や監査での受理を証明しない |

よく見られる次の3つの主張は、言い過ぎです。

- 「国外へのデータ移動を有効にしなければ、すべての生成AIが停止する」
- 「ローコードではテストを実装できない」
- 「チェックを外すことはできない」

こうした一般論ではなく、具体的な設定、機能、権限、接続に基づいて判断します。

## 未確認の事項

- **国内での処理：** M365でのデータの保存と、国内での推論は別の条件です。古い資料に書かれた日本での提供予定の年を、現在の採否の判断材料にしてはなりません。国内のモデルに接続していても、オーケストレーションまで国内で行われるとは限らないため、契約と機能ごとに確認します。
- **Purviewの対象範囲：** 「FoundryのデータはすべてPurviewの対象外である」と「すべてのプロンプトがメールボックスに保存される」という2つの一般化は撤回します。実際に使うチャネル、統合方法、保存の設定を特定してください。

関連：[ADR-E07](../adr/ADR-E07_single-decision-authority.ja.md)、[PRD](../prd.ja.md)。
