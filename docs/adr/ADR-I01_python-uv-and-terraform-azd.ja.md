# ADR-I01 実装言語はPython（uv）、IaCはTerraformとazdにする

[English](./ADR-I01_python-uv-and-terraform-azd.md) | 日本語

| 項目 | 内容 |
| --- | --- |
| 状態 | 設計採用（実装済み・Azureで稼働確認済み） |
| 初版／改訂 | 2026-11-02 |
| 関連 | [PRD](../prd.ja.md) DEC-06・14.1.2・14.2、[ADR-C01](./ADR-C01_version-kits-rules-and-evaluations.ja.md) |

コードやインフラを保守する技術者に向けて、実装言語とインフラ構築ツールを選んだ経緯を説明します。アプリケーションはPythonで書いてuvで管理し、インフラはTerraformで書いてazd（Azure Developer CLI）で配置します。

## 背景と選択肢

PRD（製品要求仕様書）では、判断DEC-06で.NET 10とBicepを推奨していました。一方、実装の依頼で求められたのは、azdによる配置、Terraform、uvで管理するPythonです。この食い違いを解消する必要がありました。

| 選択肢 | 利点 | 欠点 |
| --- | --- | --- |
| .NET 10＋Bicep（PRD原案） | 型安全。Azure標準のインフラ記述言語を使える | 依頼と合わない。Entraアプリの登録に別のツールが必要 |
| Python＋Terraform＋azd（採用） | Agent Framework（Python版GA 1.24）、lxml、評価ハーネス、pytestを1つの言語で扱える。azureadプロバイダーを使い、**Entraのアプリ、ロール、割り当ても同じインフラコード**で管理できる | 型付けが弱い。Azureの新機能にはazapiプロバイダーが必要 |

## 決定

言語はPython 3.13とし、`uv.lock`をコミットします。CIとコンテナでは`uv sync --frozen`でインストールします。型付けの弱さは、厳格モードに設定したpydantic v2（`extra="forbid"`）とpyrightで補います。

インフラはTerraform（azurerm 4.x、azapi 2.x、azuread 3.x）で構成し、`azd provision/deploy`から実行します。Container Apps JobsとEasy Authにはazapiを使います。Jobsのスケール規則では、マネージドIDを使用します。

コンテナイメージは、1つのDockerfileから`app`と`oracle`の2つを作ります。正解カタログは`oracle`にだけ含めます（[ADR-I04](./ADR-I04_isolate-oracle-image-identity-auth.ja.md)）。

## 結果と検証

単体テストからエンドツーエンドテストまで、67件のテストがすべて成功しました。ruff、pyright、terraform validate、tflint、Trivy（HIGH/CRITICAL 0）にも合格しています。

`azd provision`、`azd deploy`の順に実行し、Japan Eastですべてのリソースが稼働することを確認しました。内訳は、Container Apps 6、Jobs 5、SQL 3、Storage 3、Key Vault 2、Private Endpoint 11です。

Azureで動かして初めて見つかった問題が2件あります。SQLiteでは`IS 1`という式も、VARCHARの長さを超える値も受け付けられていましたが、SQL Serverではどちらも受け付けられませんでした。いずれも修正し、回帰テストを追加しています。**SQLの方言の違いは、クラウドで初めて表面化することがあります**。そのため、SQL Serverのサービスコンテナを使うテストをCIに加えることも、この判断に含めました。

## 再評価の条件

- 本番相当の利用で、契約の型に関する不具合が繰り返し発生する場合は、契約層だけを型付き言語へ移す案と現在の設計を比較します。
- azdのTerraform対応はまだプレビューです。機能が不足する場合は、Terraformの直接実行とGitHub Actionsへ移行します。フックはシェルスクリプトとして移植できます。
