# Q03 GitHub：供給網と業務ランタイムの境界

[English](./Q03_github.md) | 日本語

**問い：** この案件で、GitHubとCopilotを安全に使えるのはどこまでか。それらで賄えないものは何か。

**結論：** GitHubは、機密を含まないキットと合成資産をレビューし、テストする場所の候補である。Copilotは、それらを開発する人を助ける。どちらも、5つのAIエージェントの役割を動かす業務ランタイムではない。使っているからといって、実装が完成したことにもならない。銀行の機密は、どちらにも渡さない。

**状態：** 2026-11-02時点。共通の状態と限界：[ドキュメント索引](../README.ja.md#表記と限界)。

## 出典と確認範囲

2026-11-02に読み直したのは、Q03-S003、Q03-V01、Q03-S011、Q03-S012の4件である。ほかは以前の調査から残した参照先で、再確認していない。

| ID | 一次資料 | 今回の扱い |
| --- | --- | --- |
| Q03-S001 | [GHEデータレジデンシー](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/about-github-enterprise-cloud-with-data-residency) | 旧調査参照。導入の前に、契約、対象国、保存範囲を再確認する |
| Q03-S002 | [保存データの範囲](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/about-storage-of-your-data-with-data-residency) | 旧調査参照。テレメトリ、サポート、機能ごとの例外を確認する |
| Q03-S003 | [Copilotデータレジデンシー](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/github-copilot-with-data-residency) | 2026-11-02に再確認。対象は米国とEUなので、日本国内で推論する証拠にはできない |
| Q03-S004 | [GHEネットワーク](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/network-details-for-ghecom) | 旧調査参照。ランナーの所在地と、モデルが推論する場所は別である |
| Q03-S014 | [Artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations) | 来歴の概念の参照先。利用プランと署名基盤は、実装の前に確認する |
| Q03-V01 | [SLSA v1 Build Level 3](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/increase-security-rating) | 2026-11-02に再確認。再利用ワークフロー、attestation、消費側が発行元とワークフローを検証する方法を説明している |
| Q03-S009 | [Copilotプラン](https://docs.github.com/en/copilot/get-started/plans) | Q08の旧価格入力。今回取得し直していない |
| Q03-S011 | [Actions料金](https://docs.github.com/en/billing/reference/actions-runner-pricing) | 2026-11-02に再確認。Linux 8-coreは0.022 USD/分 |
| Q03-S012 | [GitHub Advanced Security料金](https://github.com/security/plans) | 2026-11-02に再確認。アクティブコミッター1人・1か月あたり、Secret Protectionは19 USD、Code Securityは30 USD |
| Q03-S013 | [GitHub料金](https://github.com/pricing) | Q08の旧価格入力。今回取得し直していない |

引用を1か所訂正した。以前のQ03-S012はSLSAではなく料金を指していた。そのため、SLSAの説明の出典はQ03-V01に改めた。

課金の単位、契約、プラン、含まれる利用量は、導入の前に確認する。

## 現行設計への適用

**GitHubに置いてよいもの。** 利用する権限があり機密を含まないコード、公開できる仕様、ゼロから作った合成資産だけである。銀行の機密ソースコード、プロファイルの実際の値、詳細ログ、秘密の期待値は、中央のCIへ送らない。self-hosted runnerでも同じであり、ログ、成果物、例外時の経路まで検査する。

**銀行がキットを受け取る方法。** 銀行は、署名済みのOCIキットを国内のコンテナーレジストリ（ACR）から取得する。そのうえで、ダイジェスト、信頼する発行元、ワークフロー、許可された版を検証する。署名と来歴から分かるのは、キットの出どころである。内容の正しさまでは分からないので、独立したオラクル（合否を決める判定器）、テスト、レビューが別に必要になる。

**GitHub側の統制では賄えないこと：**

- push protectionは、特定のパターンを検出する機能である。顧客情報や業務情報の流出を完全に防ぐもの（DLP）ではない。アクセスの分離、送信してよい項目を定めたスキーマ、検査、監査と組み合わせる。
- リポジトリに設定した除外やポリシーが、すべてのCopilotクライアントと機能に効くとは限らない。機能ごとに対応範囲を確認し、制御できない経路では機密を扱わない。
- 国内のモデルを自分で持ち込んでも、補助モデル、ツール、ログ、テレメトリまで国内になるわけではない。

## 実装資産の訂正

この調査の初版は、`src/agent_harness`、採点用のYAML、そのハーネス専用のエージェント、固定したデモ出力を挙げていた。いずれも、本ケースに提供された資産としては確認できない。これらを根拠にした「既存MVP」「最短実装」「E2Eの流れは対応済み」という主張は撤回する。

必要な実装と受入の条件は、[PRD](../prd.ja.md)と[検証計画](../validation.ja.md)にある。存在しないファイルを使うコマンドを、実行手順として示してはならない。

## まだ分かっていないこと

- GitHub Enterpriseのデータレジデンシーの契約、対象国、保存範囲、機能ごとの例外。
- attestationに使うプランと署名基盤。
- CopilotとGitHubのプランの現在の価格。今回は取得し直していない。
