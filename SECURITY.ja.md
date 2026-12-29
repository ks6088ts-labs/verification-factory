# セキュリティポリシー

[English](./SECURITY.md) | 日本語

## 脆弱性の報告

脆弱性を見つけた場合は、公開のIssue・Pull Request・Discussionに書かず、メンテナー（[@ks6088ts](https://github.com/ks6088ts)）へ非公開で連絡してください。リポジトリがpublicの場合は、GitHubの[非公開の脆弱性報告](https://docs.github.com/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)を使えます。

報告には次を含めてください。

- 影響を受けるファイル・エンドポイント・Azureリソースと、該当するコミット
- 再現手順（合成データだけで再現できる形）
- 想定される影響（行間の分離、承認の職務分離、証跡の真正性、国内処理など）

## 対象範囲

| 区分 | 例 |
| --- | --- |
| 対象 | `src/factory/` のアプリ、`infra/` のTerraform、`.github/workflows/`、`Dockerfile`、`scripts/azd/` |
| 対象外 | 合成データの内容そのもの、デモ用の開発ログイン（`factory dev` のローカル専用機能）、依存パッケージ自体の脆弱性（上流へ報告） |

## 前提

- このリポジトリは**合成データだけ**を扱う。実在の銀行・顧客・電文・本番ログを報告に含めないでください。
- 本番決済への経路、資格情報、切替・切戻しの実行手段は存在しない設計である。そうした経路を作れる問題は重大度を高く扱う。
- 依存関係・GitHub Actions・Gitフックの更新はDependabotが待機期間を置いて継続的に行う。コード・IaC・イメージはCodeQL（Pythonとワークフロー）とTrivy、ロックした依存関係はpip-audit、Git履歴全体の秘密情報はgitleaks、ワークフローはzizmorで検査する。これらはPull Requestごとと週次で実行する。
