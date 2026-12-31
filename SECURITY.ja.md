# セキュリティポリシー

[English](./SECURITY.md) | 日本語

## 脆弱性の報告

脆弱性を見つけた場合は、公開のIssue、Pull Request、Discussionには書かず、メンテナー（[@ks6088ts](https://github.com/ks6088ts)）に非公開で連絡してください。公開リポジトリの場合は、GitHubの[非公開の脆弱性報告](https://docs.github.com/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)も利用できます。

報告には、次の情報を含めてください。

- 影響を受けるファイル、エンドポイント、Azureリソースと、該当するコミット
- 合成データだけを使った再現手順
- 想定される影響（銀行間の分離、承認の職務分離、証拠の完全性、国内処理など）

## 対象範囲

| 区分 | 例 |
| --- | --- |
| 対象 | `src/factory/` のアプリケーション、`infra/` のTerraform、`.github/workflows/`、`Dockerfile`、`scripts/azd/` |
| 対象外 | 合成データの内容そのもの、デモ用の開発ログイン（`factory dev` のローカル専用機能）、依存パッケージ自体の脆弱性（開発元に報告） |

## 前提

- このリポジトリで扱うのは**合成データだけ**です。実在の銀行、顧客、電文、本番ログに関する情報は、報告に含めないでください。
- 本番決済への経路や資格情報、切り替えや切り戻しを実行する手段は、設計上存在しません。そのため、こうした経路を作れてしまう問題は、重大度が高いものとして扱います。
- 依存関係、GitHub Actions、Gitフックは、Dependabotが待機期間を置きながら継続的に更新しています。検査には、コード、IaC、イメージにCodeQL（Pythonとワークフロー）とTrivy、ロック済みの依存関係にpip-audit、Gitの全履歴に含まれる秘密情報の検出にgitleaks、ワークフローにzizmorを使います。これらのスキャンは、Pull Requestごとに加えて週次でも実行します。
