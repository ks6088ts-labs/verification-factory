# ADR-I01 実装言語をPython（uv）、IaCをTerraform＋azdにする

[English](./ADR-I01_python-uv-and-terraform-azd.md) | 日本語

| 項目 | 内容 |
| --- | --- |
| 状態 | 設計採用（実装済み・Azureで稼働確認済み） |
| 初版／改訂 | 2026-11-02 |
| 関連 | [PRD](../prd.ja.md) DEC-06・14.1.2・14.2、[ADR-C01](./ADR-C01_version-kits-rules-and-evaluations.ja.md) |

コードまたはインフラを保守する技術者のための記録である。アプリケーションはPythonで書き、uvで管理する。インフラはTerraformで書き、azd（Azure Developer CLI）で配置する。

## 背景と選択肢

PRD（製品要求仕様書）は.NET 10とBicepを推していた（判断DEC-06）。一方、実装の依頼は、azdによる配置、Terraform、uvで管理するPythonを求めていた。両者の食い違いを解消する必要があった。

| 選択肢 | 利点 | 欠点 |
| --- | --- | --- |
| .NET 10＋Bicep（PRD原案） | 型安全。Azure標準のインフラ記述言語 | 依頼と合わない。Entraアプリの登録に別のツールが要る |
| Python＋Terraform＋azd（採用） | Agent Framework（Python版GA 1.24）、lxml、評価ハーネス、pytestを一つの言語で扱える。azureadプロバイダーにより、**Entraのアプリ、ロール、割当も同じインフラコード**に入る | 型が弱い。Azureの新機能はazapiプロバイダーで補う |

## 決定

**言語。** Python 3.13を使い、`uv.lock`をコミットする。CIとコンテナでは`uv sync --frozen`でインストールする。型の弱さは、厳格に設定したpydantic v2（`extra="forbid"`）とpyrightで補う。

**インフラ。** Terraform（azurerm 4.x、azapi 2.x、azuread 3.x）を`azd provision/deploy`から実行する。Container Apps JobsとEasy Authにはazapiを使う。Jobsのスケール規則はマネージドIDを使う。

**イメージ。** 1つのDockerfileから`app`と`oracle`の2つを作る。正解カタログを含むのは`oracle`だけである（[ADR-I04](./ADR-I04_isolate-oracle-image-identity-auth.ja.md)）。

## 結果と検証

単体試験から通し試験まで、67件の試験がすべて通った。ruff、pyright、terraform validate、tflint、Trivy（HIGH/CRITICAL 0）も通った。

`azd provision`、`azd deploy`の順に実行し、Japan Eastで全リソースが稼働した。内訳は、Container Apps 6、Jobs 5、SQL 3、Storage 3、Key Vault 2、Private Endpoint 11である。

Azureで初めて表面化した問題が2件ある。SQLiteは`IS 1`という式と、VARCHARの長さを超える値を受け入れたが、SQL Serverは受け入れなかった。どちらも修正し、回帰テストを付けた。**SQLの方言の違いは、クラウドで初めて現れることがある**。そのため、SQL Serverのサービスコンテナを使う試験をCIに加えることも決めた。

## 再評価条件

- **本番相当の利用で、契約の型に関する不具合が続く場合。** 契約層だけを型付き言語へ移す案と比較する。
- **プレビュー段階にあるazdのTerraform対応では足りない場合。** Terraformの直接実行とGitHub Actionsへ移す。フックはシェルスクリプトとして移植できる。
