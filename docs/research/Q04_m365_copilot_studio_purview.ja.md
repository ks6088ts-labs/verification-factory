# Q04 ローコード・承認・文書保全

[English](./Q04_m365_copilot_studio_purview.md) | 日本語

**問い：** Microsoft 365、Copilot Studio、Teams、PurviewをMVPに入れるべきか。また、人の判断の正本はどのシステムに置くべきか。

**結論：** どの製品もMVPに必須ではない。MVPでは、軽量なWeb UIと中央SQLの1か所に判断を記録する。製品を加えるのは、機能ごとの処理場所と、人の判断の正本をどこに置くかを確認した後とする。

**状態：** 2026-11-02時点。共通の状態と限界：[ドキュメント索引](../README.ja.md#表記と限界)。

## 出典と確認範囲

最初の3件は2026-11-02に読んだ。Purviewの2件は旧調査参照で、再確認していない。

| ID | 一次資料 | 確認した範囲 |
| --- | --- | --- |
| Q04-S001 | [Power Platformの生成AIの処理場所](https://learn.microsoft.com/en-us/power-platform/admin/geographical-availability-copilot) | 2026-11-02。条件は、地域間のデータ移動、容量、機能によって異なる。表では、日本の環境が使うAzure OpenAIのホストは米国となっている |
| Q04-S007 | [Teams Approvalsの管理](https://learn.microsoft.com/en-us/microsoftteams/approval-admin) | 2026-11-02。承認は既定のDataverseに、テンプレートへの回答はFormsにも保存される。復元と保持の条件は採用時に確認する |
| Q04-V01 | [Pipelinesの承認・チェック](https://learn.microsoft.com/en-us/azure/devops/pipelines/process/approvals?view=azure-devops) | 2026-11-02。リソース管理者は、チェックを無効にしたりバイパスしたりできる。誰が行ったかは記録される |
| Q04-S009 | [Purview Audit](https://learn.microsoft.com/en-us/purview/audit-solutions-overview) | 旧調査参照。保持期間、対象、ライセンスは再確認していない |
| Q04-S010 | [Records management](https://learn.microsoft.com/en-us/purview/records-management) | 旧調査参照。規制レコードなどの設定と、保全・削除の条件を採用時に確認する |

旧料金の参照先が3件残っている。単価は今回取得し直していない。

- Q04-S004：[Copilot Studio pricing](https://www.microsoft.com/en-us/microsoft-365-copilot/pricing/copilot-studio)
- Q04-S005：[Retail Prices API](https://prices.azure.com/api/retail/prices)
- Q04-S006：[Agent 365](https://www.microsoft.com/en-us/microsoft-agent-365)

これらはQ08の過去の計算に使った入力であり、現在の見積もりとして読んではならない。

## 判断

決め手は、判断ごとに正本を1つに絞ることである。2つのシステムがどちらも承認できると、内容が食い違うおそれがある。

| 選択 | 現在の提案 | 理由と制約 |
| --- | --- | --- |
| MVPの承認 | 軽量なWeb UIと中央SQL | 対象の版、期限、職務分離、失効を1つの正本で扱う |
| 実運用との統合 | ITサービス管理システム（ITSM）を正本とし、Pipelinesは確認ゲートとして使う | 両方に独立した判断をさせない。通信断、古い版、管理者による例外を試験する |
| Teams | 将来の通知手段と入口 | 機密を載せない。通知に失敗したら未到達と表示する |
| Copilot Studio | 条件付きの代替案 | 外部の検証基盤と統合できる。プランナー、接続するモデル、コネクタ、記録が適合するかは確認が必要である |
| SharePointとPurview | 保持や公開の業務に必要な場合に加える | 銀行の詳細を中央へ複製しない。ラベルは、内容の妥当性も監査での受理も証明しない |

次の3つは、言い過ぎである。

- 「国外移動を許可しなければ、すべての生成AIが停止する」
- 「ローコードではテストを実装できない」
- 「チェックは外せない」

具体的な設定、機能、権限、接続構成を見て判断する。

## まだ分かっていないこと

- **国内での処理。** M365でのデータの保存と、国内での推論は別の条件である。古い資料にある日本向けの提供予定年を、現在の採否の理由にしない。国内のモデルに接続しても、オーケストレーションまで国内とは限らない。契約と機能ごとに確認する。
- **Purviewの対象範囲。** 2つの一般化を撤回する。Foundryの全データがPurviewの対象外だという主張と、すべてのプロンプトがメールボックスに保存されるという主張である。実際に使う利用チャネル、連携機能、保存設定を特定する。

関連：[ADR-E07](../adr/ADR-E07_single-decision-authority.ja.md)、[PRD](../prd.ja.md)。
