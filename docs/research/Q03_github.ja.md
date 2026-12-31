# Q03 GitHub：サプライチェーンと業務ランタイムの境界

[English](./Q03_github.md) | 日本語

本プロジェクトでGitHubとCopilotを安全に使える範囲と、それだけでは対応できない点をまとめたノートです。

GitHubは、機密情報を含まないキットと合成資産のレビュー・テストに使う候補です。Copilotは、開発者がそれらを書く作業を支援します。どちらも、5つのAIエージェントの役割を動かすランタイムではなく、使っているからといって実装が完了したことにもなりません。また、銀行の機密情報はどちらにも入れてはなりません。

内容は2026-11-02時点のものです。共通の状態と限界は[ドキュメント索引](../README.ja.md#表記と限界)を参照してください。

## 出典と確認範囲

2026-11-02に読み直したのは、Q03-S003、Q03-V01、Q03-S011、Q03-S012の4件です。そのほかは以前の調査から引き継いだ参照先で、再確認していません。

| ID | 一次資料 | 扱い |
| --- | --- | --- |
| Q03-S001 | [GHEデータレジデンシー](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/about-github-enterprise-cloud-with-data-residency) | 旧調査参照。採用前に、契約、対象国、保存範囲を再確認する |
| Q03-S002 | [保存データの範囲](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/about-storage-of-your-data-with-data-residency) | 旧調査参照。テレメトリ、サポート、個別機能に関する例外を確認する |
| Q03-S003 | [Copilotのデータレジデンシー](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/github-copilot-with-data-residency) | 2026-11-02に再確認。対象は米国とEUのため、日本国内で推論する証拠にはならない |
| Q03-S004 | [GHEのネットワーク](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/network-details-for-ghecom) | 旧調査参照。ランナーの場所と、モデルが推論する場所は異なる |
| Q03-S014 | [Artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations) | 来歴の概念に関する参照先。実装前に、プランと署名基盤を確認する |
| Q03-V01 | [SLSA v1 Build Level 3](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/increase-security-rating) | 2026-11-02に再確認。再利用可能なワークフロー、アテステーション、利用側が発行元とワークフローを検証する方法を説明している |
| Q03-S009 | [Copilotのプラン](https://docs.github.com/en/copilot/get-started/plans) | Q08で使った過去の価格の入力。取得し直していない |
| Q03-S011 | [Actionsの料金](https://docs.github.com/en/billing/reference/actions-runner-pricing) | 2026-11-02に再確認。Linux 8-coreは0.022 USD/分 |
| Q03-S012 | [GitHub Advanced Securityの料金](https://github.com/security/plans) | 2026-11-02に再確認。アクティブコミッター1人・1か月あたり、Secret Protectionは19 USD、Code Securityは30 USD |
| Q03-S013 | [GitHubの料金](https://github.com/pricing) | Q08で使った過去の価格の入力。取得し直していない |

引用を1件訂正しました。以前のQ03-S012はSLSAではなく料金のページを指していたため、SLSAの説明にはQ03-V01を引用するように改めています。

採用前に、課金単位、契約、プラン、含まれる利用量を確認してください。

## 現行設計への適用

GitHubに置いてよいのは、利用する権限があり機密情報を含まないコード、公開できる仕様、一から作った架空の合成資産に限ります。銀行の機密ソースコード、プロファイルの実際の値、詳細なログ、非公開の期待結果を、中央のCIに送ってはなりません。セルフホステッドランナーにも同じ規則が当てはまるため、ログ、成果物、例外経路も検査します。

銀行は、署名付きのOCIキットを国内のコンテナーレジストリ（ACR）から取得し、ダイジェスト、信頼する発行元、ワークフロー、許可されたバージョンを検証します。署名と来歴から分かるのは、キットの出所であって、内容の正しさではありません。そのため、独立したオラクル（合否を判定する独立したサービス）、テスト、レビューも引き続き必要です。

GitHub自体の統制だけでは、次の点に対応できません。

- push protectionが検出するのは特定のパターンだけで、顧客情報や業務情報の流出を完全には防げません。アクセスの分離、送信してよい内容を定めたスキーマ、検査、監査と組み合わせます。
- リポジトリに設定した除外やポリシーが、すべてのCopilotクライアントや機能に適用されるとは限りません。機能ごとに適用範囲を確認し、制御できない経路では機密データを扱わないでください。
- 国内のモデルを自分で用意しても、補助モデル、ツール、ログ、テレメトリまで国内に収まるわけではありません。

## 実装資産に関する訂正

この調査の初版では、`src/agent_harness`、採点用のYAMLファイル、そのハーネス専用のエージェント、固定のデモ出力を挙げていました。しかし、いずれも本件のために提供された資産であることを確認できませんでした。そのため、これらを根拠とする「既存MVP」「最短の実装」「エンドツーエンドのフローは対応済み」という主張を撤回します。

必要な実装と受け入れについては、[PRD](../prd.ja.md)と[検証計画](../validation.ja.md)で説明しています。存在しないファイルに対するコマンドを、実行手順として示してはなりません。

## 未確認の事項

- GitHub Enterpriseのデータレジデンシーに関する契約、対象国、保存範囲、機能ごとの例外
- アテステーションに使用するプランと署名基盤
- 今回取得し直していない、CopilotとGitHubのプランの現在の価格
