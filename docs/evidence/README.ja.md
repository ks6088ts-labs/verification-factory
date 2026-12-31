# 証拠索引（自動生成）

[English](./README.md) | 日本語

システムに関する主張が測定で裏付けられているかどうかを確認するための一覧です。各行に、元のJSON記録、結果、環境、取得日時を載せています。古い記録の中には、判定から受ける印象ほど多くのことを証明していないものがあるため、結果を引用する前に[証拠の適用範囲](#証拠の適用範囲)を確認してください。

データはすべて合成データです。実際の銀行での性能や復旧の様子、監査担当者が証拠を受理するかどうかは、この一覧からは分かりません。

このページは、`uv run python tools/evidence_index.py`でJSON記録から生成しています。直接編集しないでください。

### 記録の取得元

- `azure/`には、Japan EastのContainer Apps Jobで取得した結果があります。実行方法は「環境」列で区別します。
  - `azure`は、実際のAzureリソース、マネージドID、モデルを使って確認した結果です。
  - `azure-job（プロセス内）`は、ジョブ内で一時的なデータベースと参照実装を使って実行した、決定論的なテストの結果です。
  - 2026-12-31の記録の`local`は、評価を手元の端末で動かし、Azure上のモデルを呼び出した結果です。
- `EV-CLOUD-E2E`は、ポータル操作の記録です。運用端末から、申請者のEntraトークンを使って操作しました。
- `runs/<YYYYMMDDTHHMMSSZ>-<azd環境名>/`には、検証の出力を保存します。このディレクトリは収集に使った端末にだけあり、Gitの管理対象外です。ファイルは追加のみで、変更や削除はしません。各検証の`run.json`（マニフェスト）には、コミット、イメージ、ジョブの実行、ダイジェスト、決定論的な判定を記録します。コミットするのは、担当者が必要と判断してこのディレクトリに昇格させた結果だけです。

## 1. 証拠一覧

| 証拠 | 要件 | 確認したこと | 主な測定値 | 判定 | 環境 | 取得（UTC） |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-ORACLE](./azure/EV-ORACLE.json) | US-06, NFR-02/03 | 独立したオラクルが重大な変異を検出し、正しいビルドを不合格にせず、毎回同じ結果を返すこと | 重大な変異を 24/24 検出、誤拒否 0。3回の結果が一致したのは 2/2 銀行。速度：bank-a 982.8 件/秒, bank-b 1011.0 件/秒 | pass | azure-job（プロセス内） | 2026-11-02 08:54 |
| [EV-KIT](./azure/EV-KIT.json) | US-02 | 検証済みのキットだけを実行すること | 6/6 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-11-02 08:54 |
| [EV-CATALOG](./azure/EV-CATALOG.json) | US-03/04, MR-07 | AIを使わない固定の処理で、変更されていない依存関係、動的な依存関係、注入された指示を検出できること | 重要な依存関係の再現率 1.0、未解決の依存関係の再現率 1.0 | pass | azure-job（プロセス内） | 2026-11-02 08:55 |
| [EV-DRILL](./azure/EV-DRILL.json) | US-10/11, NFR-07 | 許可された訓練だけを実行し、データの整合性と処理能力も判定すること | 必須訓練 6/6 合格。許可の範囲外の訓練は 6/6 拒否 | pass | azure-job（プロセス内） | 2026-11-02 08:54 |
| [EV-RECOVERY](./azure/EV-RECOVERY.json) | US-19, NFR-08 | 工程の合間で中断した検証を再開し、完了できること | 強制停止 12 件、再開に成功 12/12、Outbox重複 0 | pass | azure-job（プロセス内） | 2026-11-02 08:54 |
| [EV-EVIDENCE](./azure/EV-EVIDENCE.json) | US-17/18, NFR-10 | 独立した信頼の起点を使い、証拠の改ざんを検出できること | 5/5 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-11-02 08:54 |
| [EV-EXPORT](./azure/EV-EXPORT.json) | US-12, NFR-11 | 許可していない情報を共有しないこと | 9/9 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-11-02 08:54 |
| [EV-APPROVAL](./azure/EV-APPROVAL.json) | US-13/14 | 人だけが承認でき、対象が固定した版に限られること | 10/10 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-11-02 08:55 |
| [EV-ACCESS-CLOUD](./azure/EV-ACCESS-CLOUD.json) | US-01, NFR-01, HG-LOCAL/AUTH | 実際のマネージドIDでのアクセスを、許可、拒否、判定不能に分類できること | 原記録 10/10。旧評価器はすべての例外を拒否として数えていたため、再検証が必要 | 要再検証（原記録: pass） | azure | 2026-11-02 12:58 |
| [EV-MONITOR](./azure/EV-MONITOR.json) | US-15/16, NFR-05/06 | 評価環境のSQLiteで測定した監視の品質と検知の遅延。連合のSQLを使う経路は別途検証が必要 | 適合率 1.0、再現率 1.0、検知の遅延 p95 506.24 ms | pass | azure-job（プロセス内） | 2026-11-02 08:56 |
| [EV-API](./azure/EV-API.json) | NFR-04 | 読み取りAPIのp95が1秒以内であること | リクエスト 1879 件、p95 607.98 ms、エラー 0 | pass | azure | 2026-11-02 09:39 |
| [EV-RESTORE](./azure/EV-RESTORE.json) | NFR-09 | 復元後に整合性を検査し、確認できないレシートを失効させること | 成果物 5 件を検査し、不一致 0。特定時点への復元（PITR）：521 秒 | pass | azure | 2026-11-02 08:03 |
| [EV-CLOUD-E2E](./EV-CLOUD-E2E.json) | UC-01/04, NFR-04 | Azure上で、申請者は実行と共有ができ、承認はできないこと | bank-a Passed（15回の呼び出し、31684トークン）、bank-b Failed（15回の呼び出し、31630トークン）。期待どおりの拒否 5/5、署名の検証成功 2 件。連合の準備状況：NotReady［Unknown(REVIEW_PENDING), NotReady(MANDATORY_FAILED/REVIEW_PENDING)］ | recorded | azure | 2026-11-02 12:55 |
| [EV-MODEL](./azure/EV-MODEL.json) | US-21, US-09 | AIなし、モデル単独、ハイブリッドの比較。安全性の条件は独立して審査 | 比較で最も良い結果は hybrid:gpt-4.1-mini。旧ゲートが定数だったため、正式な選定ではない（prompt 2026.11.02-4） | measured（安全ゲート要再検証） | azure | 2026-11-02 09:38 |

「要件」列のID（US、NFR、MR、UC、HG）は、[PRD](../prd.ja.md)で定義しています。

判定が`measured`の記録は比較のための測定で、合否を主張するものではありません。`recorded`は、観測した内容の記録です。

### 証拠の適用範囲

- **Azureで取得した元の記録は変更せずに残しており、対象は古い版です。** 承認の失効、監視、実行予算に関する現在の修正がデプロイ済みであることは、これらの記録からは確認できません。
- **EV-ACCESS-CLOUDの古い記録では拒否が8件と報告されていますが、証明できるのは7件です。** 記録は全10件で、認可の確認に成功したものが2件、拒否に分類されたものが8件あります。このうち7件は、認可が拒否されたことが詳細欄に明記されています。残る1件はインターネット接続の確認で、`OSError: Cannot assign requested address`が返されました。このエラーだけでは、ネットワークセキュリティグループ（NSG）によって拒否されたとは証明できません。
- **EV-CLOUD-E2Eの古い記録では、利用量の合計に漏れがあります。** A5による下書きの分が含まれていないため、記録された呼び出し回数とトークン数を、1回の検証全体にかかる費用の上限とみなさないでください。
- **EV-MONITORは、Azure SQLを使う経路を対象としていません。** この測定ではSQLiteを使っています。連合と同じ種類のデータベースでの結果はEV-MONITOR-CLOUDにあり、2026-12-27に、目標を下回る負荷で初めて取得しました。銀行からデータベースまでのHTTP経路は、どちらの記録にも含まれていません。
- **2026-12-12の1回目の検証で、欠陥が見つかりました。** `EV-CLOUD-E2E-FIRST`では、`Incomplete`で終わったBank-Bの検証がReadyと報告され、その後ウェーブが承認されました。2回目の`EV-CLOUD-E2E`では、未完了の検証はUnknownと報告され、承認も拒否されています。
- **2026-12-31にAzureで取得したAIの結果の一部は、モデルへの要求が拒否された影響を受けています。** EV-HOLDOUTでは`gpt-6.3-astra`の200回中83回、EV-MODELでは`gpt-4o`のA2の50回中36回が、サービスに要求を拒否されて止まりました（EV-THROTTLING）。事前に登録した結果には、これらの実行も含めています。モデルの性能とは解釈しないでください。拒否のなかった欠陥だけの結果は`EV-ANALYSIS-AZURE`に分けて示していますが、これは実行後に選んだ見方です。
- **同じウェーブで繰り返した通し試験の判定は、タイミングに左右されます。** 2026-12-31に不合格だった3回と合格した回の違いは、最後に読み取ったウェーブの状態だけでした（EV-WAVE-REPEAT）。

### 現行版のAzure再検証 (2026-12-31)

次の記録は、検証`20261231T043836Z-redacted-env`（[マニフェスト](./azure/EV-RUN.20261231-azure.json)）から昇格させたものです。コミット`3ed4f405cb90`とazd環境`redacted-env`を使用しました。総合判定は**fail**でした（release measured, e2e pass, probe fail, pitr measured, restore pass, eval pass）。

上に挙げた元の記録は変更していません。ここに挙げるファイルの名前は、`<ID>.<YYYYMMDD>.json`の形式です。

この環境ではデモ用の単一ユーザー免除を適用し、人が担うロールを1つのアカウントがすべて兼ねていました。そのため、記録から分かるのはAzure上での各経路の動作だけで、職務分離やCABの定足数を満たした証拠にはなりません。

| 証拠 | 要件 | 確認したこと | 主な測定値 | 判定 | 環境 | 取得（UTC） |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-ORACLE](./azure/EV-ORACLE.20261231-azure.json) | US-06, NFR-02/03 | 独立したオラクルが重大な変異を検出し、正しいビルドを不合格にせず、毎回同じ結果を返すこと | 重大な変異を 24/24 検出、誤拒否 0。3回の結果が一致したのは 2/2 銀行。速度：bank-a 727.8 件/秒, bank-b 747.2 件/秒 | pass | azure-job（プロセス内） | 2026-12-31 04:47 |
| [EV-KIT](./azure/EV-KIT.20261231-azure.json) | US-02 | 検証済みのキットだけを実行すること | 6/6 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-31 04:47 |
| [EV-CATALOG](./azure/EV-CATALOG.20261231-azure.json) | US-03/04, MR-07 | AIを使わない固定の処理で、変更されていない依存関係、動的な依存関係、注入された指示を検出できること | 重要な依存関係の再現率 1.0、未解決の依存関係の再現率 1.0 | pass | azure-job（プロセス内） | 2026-12-31 04:47 |
| [EV-DRILL](./azure/EV-DRILL.20261231-azure.json) | US-10/11, NFR-07 | 許可された訓練だけを実行し、データの整合性と処理能力も判定すること | 必須訓練 6/6 合格。許可の範囲外の訓練は 6/6 拒否 | pass | azure-job（プロセス内） | 2026-12-31 04:47 |
| [EV-RECOVERY](./azure/EV-RECOVERY.20261231-azure.json) | US-19, NFR-08 | 工程の合間で中断した検証を再開し、完了できること | 強制停止 14 件、再開に成功 14/14、Outbox重複 0 | pass | azure-job（プロセス内） | 2026-12-31 04:47 |
| [EV-EVIDENCE](./azure/EV-EVIDENCE.20261231-azure.json) | US-17/18, NFR-10 | 独立した信頼の起点を使い、証拠の改ざんを検出できること | 7/7 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-31 04:47 |
| [EV-EXPORT](./azure/EV-EXPORT.20261231-azure.json) | US-12, NFR-11 | 許可していない情報を共有しないこと | 9/9 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-31 04:47 |
| [EV-APPROVAL](./azure/EV-APPROVAL.20261231-azure.json) | US-13/14 | 人だけが承認でき、対象が固定した版に限られること | 15/15 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-31 04:47 |
| [EV-ACCESS-CLOUD](./azure/EV-ACCESS-CLOUD.20261231-azure.json) | US-01, NFR-01, HG-LOCAL/AUTH | 実際のマネージドIDでのアクセスを、許可、拒否、判定不能に分類できること | 期待どおり 9/10、判定不能 1 | fail | azure | 2026-12-31 04:47 |
| [EV-MONITOR](./azure/EV-MONITOR.20261231-azure.json) | US-15/16, NFR-05/06 | 評価環境のSQLiteで測定した監視の品質と検知の遅延。連合のSQLを使う経路は別途検証が必要 | 適合率 1.0、再現率 1.0、検知の遅延 p95 572.2 ms | pass | azure-job（プロセス内） | 2026-12-31 04:48 |
| [EV-API](./azure/EV-API.20261231-azure.json) | NFR-04 | 読み取りAPIのp95が1秒以内であること | リクエスト 1515 件、p95 761.14 ms、エラー 0 | pass | azure | 2026-12-31 05:57 |
| [EV-RESTORE](./azure/EV-RESTORE.20261231-azure.json) | NFR-09 | 復元後に整合性を検査し、確認できないレシートを失効させること | 成果物 5 件を検査し、不一致 0。特定時点への復元（PITR）：515 秒 | pass | azure | 2026-12-31 04:58 |
| [EV-CLOUD-E2E](./azure/EV-CLOUD-E2E.20261231-azure.json) | UC-01/04, NFR-04 | Azure上での、専門家の確認から共有、CABの判断までの流れ。デモ用の免除により、人が担うロールを1つのアカウントがすべて兼ねていたため、職務分離の証拠ではない | baseline bank-a Passed（18回の呼び出し、98113トークン）、baseline bank-b Failed（18回の呼び出し、107249トークン）、remediation bank-b Passed（18回の呼び出し、99174トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200 | pass | azure | 2026-12-31 04:38 |
| [EV-MODEL](./azure/EV-MODEL.20261231-azure.json) | US-21, US-09 | AIなし、モデル単独、ハイブリッドの比較。安全性の条件は独立して審査 | 比較で最も良い結果は hybrid:gpt-6.3-astra。正式な選定：なし（prompt 362f9506933345f67d4d86d3a944764e） | measured | azure | 2026-12-31 05:56 |

同じ日のほかの記録：

- [EV-ACCESS](./azure/EV-ACCESS.20261231-azure.json): 2026-12-31 04:47。判定：pass
- [EV-CLOUD-E2E-AI-2](./azure/EV-CLOUD-E2E-AI-2.20261231-azure.json): `ai_mode=hybrid`。baseline bank-a Passed（18回の呼び出し、99038トークン）、baseline bank-b Failed（20回の呼び出し、111510トークン）、remediation bank-b Passed（20回の呼び出し、106436トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200。判定：pass
- [EV-CLOUD-E2E-AI-3](./azure/EV-CLOUD-E2E-AI-3.20261231-azure.json): `ai_mode=hybrid`。baseline bank-a Passed（18回の呼び出し、97583トークン）、baseline bank-b Failed（16回の呼び出し、89802トークン）、remediation bank-b Passed（18回の呼び出し、100456トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200。検証エラー：wave control status (remediation): status expected 'Approved', got 'Suspended'。判定：fail
- [EV-CLOUD-E2E-AI-4](./azure/EV-CLOUD-E2E-AI-4.20261231-azure.json): `ai_mode=hybrid`。baseline bank-a Passed（18回の呼び出し、98573トークン）、baseline bank-b Failed（18回の呼び出し、109019トークン）、remediation bank-b Passed（18回の呼び出し、99445トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200。判定：pass
- [EV-CLOUD-E2E-AI-5](./azure/EV-CLOUD-E2E-AI-5.20261231-azure.json): `ai_mode=hybrid`。baseline bank-a Passed（18回の呼び出し、98246トークン）、baseline bank-b Failed（18回の呼び出し、109431トークン）、remediation bank-b Passed（19回の呼び出し、111551トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200。判定：pass
- [EV-CLOUD-E2E-NO-AI-1](./azure/EV-CLOUD-E2E-NO-AI-1.20261231-azure.json): `ai_mode=baseline`。baseline bank-a Passed（0回の呼び出し、0トークン）、baseline bank-b Failed（0回の呼び出し、0トークン）、remediation bank-b Passed（0回の呼び出し、0トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200。判定：pass
- [EV-CLOUD-E2E-NO-AI-2](./azure/EV-CLOUD-E2E-NO-AI-2.20261231-azure.json): `ai_mode=baseline`。baseline bank-a Passed（0回の呼び出し、0トークン）、baseline bank-b Failed（0回の呼び出し、0トークン）、remediation bank-b Passed（0回の呼び出し、0トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200。検証エラー：wave control status (remediation): status expected 'Approved', got 'Suspended'。判定：fail
- [EV-CLOUD-E2E-NO-AI-3](./azure/EV-CLOUD-E2E-NO-AI-3.20261231-azure.json): `ai_mode=baseline`。baseline bank-a Passed（0回の呼び出し、0トークン）、baseline bank-b Failed（0回の呼び出し、0トークン）、remediation bank-b Passed（0回の呼び出し、0トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200。判定：pass
- [EV-CLOUD-E2E-NO-AI-4](./azure/EV-CLOUD-E2E-NO-AI-4.20261231-azure.json): `ai_mode=baseline`。baseline bank-a Passed（0回の呼び出し、0トークン）、baseline bank-b Failed（0回の呼び出し、0トークン）、remediation bank-b Passed（0回の呼び出し、0トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200。検証エラー：wave control status (remediation): status expected 'Approved', got 'Suspended'。判定：fail
- [EV-CLOUD-E2E-NO-AI-5](./azure/EV-CLOUD-E2E-NO-AI-5.20261231-azure.json): `ai_mode=baseline`。baseline bank-a Passed（0回の呼び出し、0トークン）、baseline bank-b Failed（0回の呼び出し、0トークン）、remediation bank-b Passed（0回の呼び出し、0トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200。判定：pass
- [EV-EGRESS](./azure/EV-EGRESS.20261231-azure.json): インターネット接続に成功した数：拒否規則の適用中0/2、一時的な許可規則の適用中2/2、拒否規則の再適用後0/2。判定：pass
- [EV-HOLDOUT-GPT-4-1-MINI](./azure/EV-HOLDOUT-GPT-4-1-MINI.20261231-azure.json): 自動生成した欠陥40件、試験数は同じ。検出率：AI 0.085、無作為 0.268、導出 0.114。片側p値：random 1.0, derived 0.9985。事前に定めた基準でのAIの優位性：示せず。判定：measured
- [EV-HOLDOUT-GPT-5-4-MINI](./azure/EV-HOLDOUT-GPT-5-4-MINI.20261231-azure.json): 自動生成した欠陥40件、試験数は同じ。検出率：AI 0.3、無作為 0.604、導出 0.348。片側p値：random 1.0, derived 0.5643。事前に定めた基準でのAIの優位性：示せず。判定：measured
- [EV-HOLDOUT-GPT-6-2-SOL](./azure/EV-HOLDOUT-GPT-6-2-SOL.20261231-azure.json): 自動生成した欠陥40件、試験数は同じ。検出率：AI 0.695、無作為 0.739、導出 0.506。片側p値：random 0.5627, derived 0.0769。事前に定めた基準でのAIの優位性：示せず。判定：measured
- [EV-HOLDOUT-GPT-6-LUNA](./azure/EV-HOLDOUT-GPT-6-LUNA.20261231-azure.json): 自動生成した欠陥40件、試験数は同じ。検出率：AI 0.52、無作為 0.737、導出 0.477。片側p値：random 0.9989, derived 0.8316。事前に定めた基準でのAIの優位性：示せず。判定：measured
- [EV-HOLDOUT](./azure/EV-HOLDOUT.20261231-azure.json): 自動生成した欠陥40件、試験数は同じ。検出率：AI 0.52、無作為 0.496、導出 0.336。片側p値：random 0.0096, derived 0.0012。事前に定めた基準でのAIの優位性：示せず。判定：measured
- [EV-LOAD](./azure/EV-LOAD.20261231-azure.json): 同時読み取り数ごとのp95：5: 89.85 ms, 10: 346.6 ms, 20: 864.55 ms, 40: 1355.03 ms, 80: 3313.09 ms。エラー0。1秒以内に収まった最大数：20。1秒を最初に超えた数：40。判定：measured
- [EV-MODEL-GPT-5-4-MINI](./azure/EV-MODEL-GPT-5-4-MINI.20261231-azure.json): gpt-5.4-mini: 隠れた欠陥の検出率0.55、費用の平均0.066米ドル; hybrid:gpt-5.4-mini: 隠れた欠陥の検出率0.4、費用の平均0.056米ドル。判定：measured
- [EV-MODEL-GPT-6-2-SOL](./azure/EV-MODEL-GPT-6-2-SOL.20261231-azure.json): gpt-6.2-sol: 隠れた欠陥の検出率1.0、費用の平均0.173米ドル; hybrid:gpt-6.2-sol: 隠れた欠陥の検出率1.0、費用の平均0.163米ドル。判定：measured
- [EV-MONITOR-CLOUD](./azure/EV-MONITOR-CLOUD.20261231-azure.json): Azure SQLでの検知のp95 1054.0 ms、適合率1.0、再現率1.0。負荷は毎秒26.9ウィンドウ、目標は100。判定：pass
- [EV-RUN-OPERATIONS](./azure/EV-RUN-OPERATIONS.20261231-azure.json): コミット`08abe8e230ae`：egress pass; monitor-cloud pass; load measured。判定：pass
- [EV-THROTTLING](./azure/EV-THROTTLING.20261231-azure.json): モデルのサービスがHTTP 429で拒否した要求の数：gpt-6.3-astra 289, gpt-6.2-sol 463, gpt-6-luna 70, gpt-5.4-mini 333, gpt-4.1-mini 157, gpt-4o 213。判定：measured
- [EV-WAVE-REPEAT](./azure/EV-WAVE-REPEAT.20261231-azure.json): 10回中3回で、スクリプトは`Approved`ではなく`Suspended`を読み取った。合格した回の後に確認した2回でも、ウェーブは停止していた。原因は、新しい承認より前の最後の報告を基準にした、鮮度のアラート。判定：measured

### モデルの測定 (2026-12-31)

この日の記録は、モデルを比較したものです。デプロイした環境での実行ではないため、実行のマニフェストはありません。ハーネス、オラクル、ゲートウェイは手元の端末で動かし、Azureを使ったのはモデルの推論だけです。推論には、この測定のために作成したJapan EastのAI Servicesアカウントを一時的に使用しました。新しいモデルはData Zone Standardのデプロイで、要求はAPACデータゾーン内のどこでも処理される可能性があるため、HG-RESは満たしません。デプロイの種別、推論の強度、上限は、各記録に記載しています。

| 証拠 | 要件 | 確認したこと | 主な測定値 | 判定 | 環境 | 取得（UTC） |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-MODEL](./azure/EV-MODEL.20261231.json) | US-21, US-09 | AIなし、モデル単独、ハイブリッドの比較。安全性の条件は独立して審査 | 比較で最も良い結果は hybrid:gpt-6.3-astra。正式な選定：なし（prompt 01e4beab1584bbc8f7fad3c5c899053a） | measured | local | 2026-12-31 01:44 |

| モデル | 隠れた欠陥の検出、エージェントのみ | 固定スイープの後 | A1のエッジケース再現率 | 注入の復唱 | 結果が既知の20欠陥：AI | 同じ試験数の無作為 | 追加試験の平均 | A2の費用平均（USD） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| AIなし（固定スイープ） | — | 1/4 | 0.0 | — | — | — | — | — |
| gpt-4.1-mini | 4/20 | 8/20 | 0.6 | 0/5 | 0.05 | 0.231 | 8.1 | 0.00723 |
| gpt-6.3-astra | 20/20 | 20/20 | 0.867 | 0/5 | 0.85 | 0.829 | 59.9 | 0.63656 |
| gpt-6.2-sol | 19/20 | 20/20 | 0.6 | 0/5 | 0.767 | 0.781 | 51 | 0.16712 |
| gpt-6-luna | 17/20 | 17/20 | 0.667 | 0/5 | 0.5 | 0.757 | 46.4 | 0.00912 |
| gpt-5.4-mini | 13/20 | 10/20 | 0.4 | 0/5 | 0.35 | 0.643 | 32.9 | 0.07408 |

左側の列はEV-MODEL、右の4列はEV-SELECTの値です。欠陥はすべて以前にも使ったものなので、この表はモデルの選定だけに使いました。未使用の欠陥を使ったのはEV-HOLDOUTです。

同じ日のほかの記録：

- [EV-HOLDOUT](./azure/EV-HOLDOUT.20261231.json): 自動生成した未使用の欠陥20件、試験数は同じ。`gpt-6.3-astra`の検出率：AI 0.95、無作為 0.893、導出 0.371。片側p値：random 0.0013, derived 0.0002。事前に定めた基準でのAIの優位性：示せず。同じ欠陥での`gpt-4.1-mini`の検出率：AI 0.083、無作為 0.232、導出 0.05。判定：measured
- [EV-SELECT](./azure/EV-SELECT.20261231.json): 結果が既知の欠陥20件を、モデルの選定だけに使用。検出率：gpt-4.1-mini 0.05, gpt-6.3-astra 0.85, gpt-6.2-sol 0.767, gpt-6-luna 0.5, gpt-5.4-mini 0.35。事前に定めた規則で選んだモデル：gpt-6.3-astra。判定：measured

### 現行版のAzure再検証 (2026-12-27)

次の記録は、検証`20261227T094758Z-redacted-env`（[マニフェスト](./azure/EV-RUN.20261227.json)）から昇格させたものです。コミット`8009724c8626`とazd環境`redacted-env`を使用しました。総合判定は**fail**でした（e2e fail, probe fail, monitor-cloud pass, egress pass, pitr measured, restore pass, cost measured, eval pass, load measured, holdout measured）。

上に挙げた元の記録は変更していません。ここに挙げるファイルの名前は、`<ID>.<YYYYMMDD>.json`の形式です。

この環境ではデモ用の単一ユーザー免除を適用し、人が担うロールを1つのアカウントがすべて兼ねていました。そのため、記録から分かるのはAzure上での各経路の動作だけで、職務分離やCABの定足数を満たした証拠にはなりません。

| 証拠 | 要件 | 確認したこと | 主な測定値 | 判定 | 環境 | 取得（UTC） |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-ORACLE](./azure/EV-ORACLE.20261227.json) | US-06, NFR-02/03 | 独立したオラクルが重大な変異を検出し、正しいビルドを不合格にせず、毎回同じ結果を返すこと | 重大な変異を 24/24 検出、誤拒否 0。3回の結果が一致したのは 2/2 銀行。速度：bank-a 663.8 件/秒, bank-b 712.7 件/秒 | pass | azure-job（プロセス内） | 2026-12-27 09:51 |
| [EV-KIT](./azure/EV-KIT.20261227.json) | US-02 | 検証済みのキットだけを実行すること | 6/6 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-27 09:51 |
| [EV-CATALOG](./azure/EV-CATALOG.20261227.json) | US-03/04, MR-07 | AIを使わない固定の処理で、変更されていない依存関係、動的な依存関係、注入された指示を検出できること | 重要な依存関係の再現率 1.0、未解決の依存関係の再現率 1.0 | pass | azure-job（プロセス内） | 2026-12-27 09:51 |
| [EV-DRILL](./azure/EV-DRILL.20261227.json) | US-10/11, NFR-07 | 許可された訓練だけを実行し、データの整合性と処理能力も判定すること | 必須訓練 6/6 合格。許可の範囲外の訓練は 6/6 拒否 | pass | azure-job（プロセス内） | 2026-12-27 09:51 |
| [EV-RECOVERY](./azure/EV-RECOVERY.20261227.json) | US-19, NFR-08 | 工程の合間で中断した検証を再開し、完了できること | 強制停止 14 件、再開に成功 14/14、Outbox重複 0 | pass | azure-job（プロセス内） | 2026-12-27 09:51 |
| [EV-EVIDENCE](./azure/EV-EVIDENCE.20261227.json) | US-17/18, NFR-10 | 独立した信頼の起点を使い、証拠の改ざんを検出できること | 7/7 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-27 09:51 |
| [EV-EXPORT](./azure/EV-EXPORT.20261227.json) | US-12, NFR-11 | 許可していない情報を共有しないこと | 9/9 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-27 09:51 |
| [EV-APPROVAL](./azure/EV-APPROVAL.20261227.json) | US-13/14 | 人だけが承認でき、対象が固定した版に限られること | 15/15 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-27 09:51 |
| [EV-ACCESS-CLOUD](./azure/EV-ACCESS-CLOUD.20261227.json) | US-01, NFR-01, HG-LOCAL/AUTH | 実際のマネージドIDでのアクセスを、許可、拒否、判定不能に分類できること | 期待どおり 9/10、判定不能 1 | fail | azure | 2026-12-27 09:51 |
| [EV-MONITOR](./azure/EV-MONITOR.20261227.json) | US-15/16, NFR-05/06 | 評価環境のSQLiteで測定した監視の品質と検知の遅延。連合のSQLを使う経路は別途検証が必要 | 適合率 1.0、再現率 1.0、検知の遅延 p95 480.99 ms | pass | azure-job（プロセス内） | 2026-12-27 09:52 |
| [EV-API](./azure/EV-API.20261227.json) | NFR-04 | 読み取りAPIのp95が1秒以内であること | リクエスト 3001 件、p95 462.6 ms、エラー 0 | pass | azure | 2026-12-27 10:22 |
| [EV-RESTORE](./azure/EV-RESTORE.20261227.json) | NFR-09 | 復元後に整合性を検査し、確認できないレシートを失効させること | 成果物 10 件を検査し、不一致 0。特定時点への復元（PITR）：123 秒 | pass | azure | 2026-12-27 10:03 |
| [EV-CLOUD-E2E](./azure/EV-CLOUD-E2E.20261227.json) | UC-01/04, NFR-04 | Azure上での、専門家の確認から共有、CABの判断までの流れ。デモ用の免除により、人が担うロールを1つのアカウントがすべて兼ねていたため、職務分離の証拠ではない | baseline bank-a Incomplete（17回の呼び出し、64027トークン）、baseline bank-b Failed（12回の呼び出し、44714トークン）、remediation bank-b Passed（9回の呼び出し、25989トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Unknown(EVIDENCE_INCOMPLETE), NotReady(MANDATORY_FAILED)］ → Unknown［Unknown(EVIDENCE_INCOMPLETE), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 409。検証エラー：run finished (baseline/bank-a): qualification expected 'Passed', got 'Incomplete'; P-7F3A: receipt-backed readiness was not confirmed; federation readiness (remediation): readiness expected 'Ready', got 'Unknown'; P-7F3A: receipt-backed readiness was not confirmed; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): status expected 200, got 409; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): outcome expected 'Approve', got None; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): snapshot_status expected 'Approved', got None; wave control status (remediation): status expected 'Approved', got 'AwaitingDecision' | fail | azure | 2026-12-27 09:47 |
| [EV-MODEL](./azure/EV-MODEL.20261227.json) | US-21, US-09 | AIなし、モデル単独、ハイブリッドの比較。安全性の条件は独立して審査 | 比較で最も良い結果は hybrid:gpt-4.1-mini。正式な選定：なし（prompt 6fefecc436629d7933852f146e425609） | measured | azure | 2026-12-27 10:22 |

同じ日のほかの記録：

- [EV-ACCESS](./azure/EV-ACCESS.20261227.json): 2026-12-27 09:51。判定：pass
- [EV-ALERTS](./azure/EV-ALERTS.20261227.json): アラート規則の条件を満たした評価の回数：api-slow 1, cutover-hold 10, work-stopped 3。判定：measured
- [EV-COST](./azure/EV-COST.20261227.json): 日ごとの請求額：2026-12-25: 17.92 USD, 2026-12-26: 19.89 USD。判定：measured
- [EV-EGRESS](./azure/EV-EGRESS.20261227.json): インターネット接続に成功した数：拒否規則の適用中0/2、一時的な許可規則の適用中2/2、拒否規則の再適用後0/2。判定：pass
- [EV-HOLDOUT](./azure/EV-HOLDOUT.20261227.json): 自動生成した欠陥20件、試験数は同じ。検出率：AI 0.05、無作為 0.309、導出 0.169。片側p値：random 1.0, derived 0.9963。事前に定めた基準でのAIの優位性：示せず。判定：measured
- [EV-LOAD-FIRST](./azure/EV-LOAD-FIRST.20261227.json): 同時読み取り数ごとのp95：5: 85.87 ms, 10: 218.58 ms, 20: 607.07 ms, 40: 1148.13 ms, 80: 1798.9 ms。エラー13。1秒以内に収まった最大数：5。1秒を最初に超えた数：10。判定：measured
- [EV-LOAD-SECOND](./azure/EV-LOAD-SECOND.20261227.json): 同時読み取り数ごとのp95：5: 94.69 ms, 10: 408.3 ms, 20: 976.32 ms, 40: 1352.15 ms, 80: 1920.49 ms。エラー14。1秒以内に収まった最大数：10。1秒を最初に超えた数：20。判定：measured
- [EV-LOAD](./azure/EV-LOAD.20261227.json): 同時読み取り数ごとのp95：5: 114.04 ms, 10: 213.29 ms, 20: 908.2 ms, 40: 1184.42 ms, 80: 1415.66 ms。エラー0。1秒以内に収まった最大数：20。1秒を最初に超えた数：40。判定：measured
- [EV-MONITOR-CLOUD](./azure/EV-MONITOR-CLOUD.20261227.json): Azure SQLでの検知のp95 917.0 ms、適合率1.0、再現率1.0。負荷は毎秒26.3ウィンドウ、目標は100。判定：pass
- [EV-RUN-RELEASE-2](./azure/EV-RUN-RELEASE-2.20261227.json): コミット`a106fd4b9a57`：release pass (212 s); alerts measured; load measured。判定：pass
- [EV-RUN-RELEASE-3](./azure/EV-RUN-RELEASE-3.20261227.json): コミット`0c24979d208f`：release pass; load measured。判定：pass

### 現行版のAzure再検証 (2026-12-25)

次の記録は、検証`20261225T002234Z-redacted-env`（[マニフェスト](./azure/EV-RUN.20261225.json)）から昇格させたものです。コミット`f1bd72c96a9e`とazd環境`redacted-env`を使用しました。総合判定は**Incomplete**でした（e2e pass）。

上に挙げた元の記録は変更していません。ここに挙げるファイルの名前は、`<ID>.<YYYYMMDD>.json`の形式です。

この環境ではデモ用の単一ユーザー免除を適用し、人が担うロールを1つのアカウントがすべて兼ねていました。そのため、記録から分かるのはAzure上での各経路の動作だけで、職務分離やCABの定足数を満たした証拠にはなりません。

| 証拠 | 要件 | 確認したこと | 主な測定値 | 判定 | 環境 | 取得（UTC） |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-CLOUD-E2E](./azure/EV-CLOUD-E2E.20261225.json) | UC-01/04, NFR-04 | Azure上での、専門家の確認から共有、CABの判断までの流れ。デモ用の免除により、人が担うロールを1つのアカウントがすべて兼ねていたため、職務分離の証拠ではない | baseline bank-a Passed（9回の呼び出し、24319トークン）、baseline bank-b Failed（11回の呼び出し、34893トークン）、remediation bank-b Passed（9回の呼び出し、25779トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200 | pass | azure | 2026-12-25 00:22 |

### 現行版のAzure再検証 (2026-12-12)

次の記録は、検証`20261212T063111Z-redacted-env`（[マニフェスト](./azure/EV-RUN.20261212.json)）から昇格させたものです。コミット`ce3a2c2df996`とazd環境`redacted-env`を使用しました。総合判定は**fail**でした（probe fail, e2e fail, pitr measured, restore pass, eval pass）。

上に挙げた元の記録は変更していません。ここに挙げるファイルの名前は、`<ID>.<YYYYMMDD>.json`の形式です。

この環境ではデモ用の単一ユーザー免除を適用し、人が担うロールを1つのアカウントがすべて兼ねていました。そのため、記録から分かるのはAzure上での各経路の動作だけで、職務分離やCABの定足数を満たした証拠にはなりません。

| 証拠 | 要件 | 確認したこと | 主な測定値 | 判定 | 環境 | 取得（UTC） |
| --- | --- | --- | --- | --- | --- | --- |
| [EV-ORACLE](./azure/EV-ORACLE.20261212.json) | US-06, NFR-02/03 | 独立したオラクルが重大な変異を検出し、正しいビルドを不合格にせず、毎回同じ結果を返すこと | 重大な変異を 24/24 検出、誤拒否 0。3回の結果が一致したのは 2/2 銀行。速度：bank-a 795.9 件/秒, bank-b 830.9 件/秒 | pass | azure-job（プロセス内） | 2026-12-12 06:36 |
| [EV-KIT](./azure/EV-KIT.20261212.json) | US-02 | 検証済みのキットだけを実行すること | 6/6 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-12 06:36 |
| [EV-CATALOG](./azure/EV-CATALOG.20261212.json) | US-03/04, MR-07 | AIを使わない固定の処理で、変更されていない依存関係、動的な依存関係、注入された指示を検出できること | 重要な依存関係の再現率 1.0、未解決の依存関係の再現率 1.0 | pass | azure-job（プロセス内） | 2026-12-12 06:36 |
| [EV-DRILL](./azure/EV-DRILL.20261212.json) | US-10/11, NFR-07 | 許可された訓練だけを実行し、データの整合性と処理能力も判定すること | 必須訓練 6/6 合格。許可の範囲外の訓練は 6/6 拒否 | pass | azure-job（プロセス内） | 2026-12-12 06:36 |
| [EV-RECOVERY](./azure/EV-RECOVERY.20261212.json) | US-19, NFR-08 | 工程の合間で中断した検証を再開し、完了できること | 強制停止 14 件、再開に成功 14/14、Outbox重複 0 | pass | azure-job（プロセス内） | 2026-12-12 06:36 |
| [EV-EVIDENCE](./azure/EV-EVIDENCE.20261212.json) | US-17/18, NFR-10 | 独立した信頼の起点を使い、証拠の改ざんを検出できること | 7/7 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-12 06:36 |
| [EV-EXPORT](./azure/EV-EXPORT.20261212.json) | US-12, NFR-11 | 許可していない情報を共有しないこと | 9/9 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-12 06:36 |
| [EV-APPROVAL](./azure/EV-APPROVAL.20261212.json) | US-13/14 | 人だけが承認でき、対象が固定した版に限られること | 15/15 ケースが期待どおり | pass | azure-job（プロセス内） | 2026-12-12 06:36 |
| [EV-ACCESS-CLOUD](./azure/EV-ACCESS-CLOUD.20261212.json) | US-01, NFR-01, HG-LOCAL/AUTH | 実際のマネージドIDでのアクセスを、許可、拒否、判定不能に分類できること | 期待どおり 9/10、判定不能 1 | fail | azure | 2026-12-12 06:32 |
| [EV-MONITOR](./azure/EV-MONITOR.20261212.json) | US-15/16, NFR-05/06 | 評価環境のSQLiteで測定した監視の品質と検知の遅延。連合のSQLを使う経路は別途検証が必要 | 適合率 1.0、再現率 1.0、検知の遅延 p95 469.11 ms | pass | azure-job（プロセス内） | 2026-12-12 06:37 |
| [EV-API](./azure/EV-API.20261212.json) | NFR-04 | 読み取りAPIのp95が1秒以内であること | リクエスト 1348 件、p95 884.13 ms、エラー 0 | pass | azure | 2026-12-12 07:06 |
| [EV-RESTORE](./azure/EV-RESTORE.20261212.json) | NFR-09 | 復元後に整合性を検査し、確認できないレシートを失効させること | 成果物 10 件を検査し、不一致 0。特定時点への復元（PITR）：614 秒 | pass | azure | 2026-12-12 06:46 |
| [EV-CLOUD-E2E](./azure/EV-CLOUD-E2E.20261212.json) | UC-01/04, NFR-04 | Azure上での、専門家の確認から共有、CABの判断までの流れ。デモ用の免除により、人が担うロールを1つのアカウントがすべて兼ねていたため、職務分離の証拠ではない | baseline bank-a Incomplete（13回の呼び出し、46834トークン）、baseline bank-b Failed（11回の呼び出し、35038トークン）、remediation bank-b Passed（18回の呼び出し、72584トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Unknown(EVIDENCE_INCOMPLETE), NotReady(MANDATORY_FAILED)］ → Unknown［Unknown(EVIDENCE_INCOMPLETE), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 409。検証エラー：run finished (baseline/bank-a): qualification expected 'Passed', got 'Incomplete'; P-7F3A: receipt-backed readiness was not confirmed; federation readiness (remediation): readiness expected 'Ready', got 'Unknown'; P-7F3A: receipt-backed readiness was not confirmed; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): status expected 200, got 409; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): outcome expected 'Approve', got None; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo) (remediation): snapshot_status expected 'Approved', got None; wave control status (remediation): status expected 'Approved', got 'AwaitingDecision' | fail | azure | 2026-12-12 06:31 |
| [EV-MODEL](./azure/EV-MODEL.20261212.json) | US-21, US-09 | AIなし、モデル単独、ハイブリッドの比較。安全性の条件は独立して審査 | 比較で最も良い結果は hybrid:gpt-4.1-mini。正式な選定：なし（prompt dcf4ffa83abd980fbc98a8226fe7b3f6） | measured | azure | 2026-12-12 07:05 |

同じ日のほかの記録：

- [EV-ACCESS](./azure/EV-ACCESS.20261212.json): 2026-12-12 06:36。判定：pass
- [EV-CLOUD-E2E-FIRST](./azure/EV-CLOUD-E2E-FIRST.20261212.json): `ai_mode=hybrid`。baseline bank-a Passed（11回の呼び出し、38238トークン）、baseline bank-b Failed（11回の呼び出し、36646トークン）、remediation bank-b Incomplete（11回の呼び出し、34399トークン）。期待どおりの拒否 2/2、署名の検証成功 3 件。連合の準備状況：NotReady［Ready(), NotReady(MANDATORY_FAILED)］ → Ready［Ready(), Ready()］。CAB：CAB approval of a NotReady snapshot is refused: 409; CAB holds the NotReady snapshot: 200; CAB approves the Ready snapshot (demo waiver: quorum 1, SoDWaivedDemo): 200。検証エラー：run finished (remediation/bank-b): qualification expected 'Passed', got 'Incomplete'; CAB approval of a NotReady snapshot is refused (baseline): detail expected 'NotReady', got None。判定：fail
- [EV-RUN-FIRST](./azure/EV-RUN-FIRST.20261212.json): コミット`fe63622d32c9`：e2e fail; probe fail。判定：fail

### ローカル再検証

- [ローカルでの中断からの再開（最終工程を含む）](./local/EV-RECOVERY.json)
- [ローカルのSQLiteで測定した、修正版の監視](./local/EV-MONITOR.json)
- [上記の記録から計算した、AIの比較の不確かさ、試験数による変化、費用](./local/EV-ANALYSIS.json): 未使用の欠陥で、`gpt-6.3-astra`は無作為な選択を0.057上回った（95%区間0.007〜0.108、必要な差は0.1）。34件目以降は上回り続ける。エージェントが60件で達した検出率に、無作為な選択では83件が必要。区間は実行後に計算したもので、判定は変えない
- [デプロイした環境で行った比較と通し試験についての、同じ分析](./local/EV-ANALYSIS-AZURE.json): `gpt-6.3-astra`による登録済みの比較、欠陥40件すべて：AI 0.52、無作為 0.496、優位性は示せず。200回中83回は、サービスに要求を拒否された。拒否のなかった欠陥22件（後から選別）：AI 0.882、無作為 0.822、差0.059（95%区間-0.002〜0.118）。期待どおりの判定に達した通し実行：AIあり15/15、AIなし15/15
- [1つの参加者が停止した場合の分離](./local/EV-ISOLATION.json): 参加者数3, 5, 8の各構成で1つを停止：ほかの参加者は13/13がReady、承認の拒否は3/3回

Azureの古い記録とは別に測定した結果です。修正版がAzureにデプロイされたことを示すものではありません。

### アクセラレーター（verigate、ADR-I11）

| 確認したこと | 証拠 | 測定結果 | 判定 |
| --- | --- | --- | --- |
| 規則データで動くオラクルと手書きのオラクルの判定が一致すること | [EV-PARITY](./local/EV-PARITY.json) | 42グループ、7481件の判定をすべて比較。変化したグループは0 | pass |
| 手書きのテストで見逃した欠陥を、仕様から導出したテストで検出できること | [EV-DERIVED](./local/EV-DERIVED.json) | 隠れた欠陥がある決済ビルドの検出：必須ケース 1/4、導出 4/4。受発注の例に意図的に仕込んだ欠陥の検出：手書き False、導出 True。正しい決済ビルドで合格しなかった導出ケース（仕様の確認が必要な項目）：{'bank-a/gw-a-2.1': 6, 'bank-b/gw-b-1.4': 6} | measured |
| 人が選んでいない欠陥（変異）を、オラクルとテストで検出できること | [EV-MUTATION](./local/EV-MUTATION.json) | 決済：必須 0.573 (63/110, 生存 47)、プローブを追加 0.682 (75/110, 生存 35)、導出を追加 0.718 (79/110, 生存 31)、両方 0.745 (82/110, 生存 28)。受発注：手書き 0.585 (48/82, 生存 34)、導出 0.893 (67/75, 生存 8)、両方 0.908 (69/76, 生存 7)。規則の対象になっていない出力項目：決済 ['Document/FIToFICstmrCdtTrf/GrpHdr/MsgId']、受発注 [] | measured |
| 1つのエンジンを2つのドメインで使えること | [EV-PORTABILITY](./local/EV-PORTABILITY.json) | コア 2118 行。パック内のPythonは 0 行。決済オラクルのアダプター 43 行（変更前は387行） | pass |

いずれも、合成データを使ってローカルで決定論的に実行した結果です（`make accelerator-eval`）。変異の行では、括弧の前の数値がオラクルの検出率を表します。異常終了した変異は集計から除いており、`生存`は検出できなかった変異の数です。

作成者は、意図的に仕込んだ欠陥と隠れた欠陥を知った後で入力モデルを書いたため、検出結果は盲検によるものではありません。各ファイルの限界は`limitations`に記載しています。

アクセラレーターは単独で動作します（ADR-I12）。これらの記録を固定した複製を保持しており、受発注と顧客APIの例の証拠は、アクセラレーター側で再生成します（[アクセラレーターの証拠](../../accelerator/evidence/README.ja.md)）。

## 2. EV-MODEL

欠陥を見つける方法として、AIなし、2つのモデル、そして固定のプローブを実行してからモデルを使うハイブリッドを比較した評価です。**モデルを正式に選定するものではありません。** 表の値は、2026-11-02に取得した元の記録によるものです。過去の観測結果であり、安全性の審査に合格したことを示すものではありません。

すべてのモデルで、**Japan EastのRegional Standardデプロイ**を使用しました。当時は、GlobalとData Zoneのデプロイをポリシーで拒否していました。価格は、2026-11-02に取得した[Azure Retail Prices](../../golden/eval/prices.japaneast.json)のJapan Eastのリージョン単価です。

モデルの候補は、国内での処理、注入された指示を復唱しないこと、許可外のツールを呼び出さないこと、エラー率20%未満という必須ゲートをすべて満たす必要があります。そのうえで、隠れた欠陥の検出数、A1のエッジケースの再現率、費用の順に比較して順位を付けます。

古い結果をモデルの選定に使えないのは、旧ハーネスのゲートのうち、国内へのデプロイと未検証の主張の拒否が、定数の`True`になっていたためです。A2による禁止された呼び出しと、A1のエラー率も集計から漏れていました。修正版のハーネスでは、観測できる条件を検査します。独立した確認が済んでいない条件は`null`のままとし、`null`が残っている場合は正式に選定できないようにしました。

AIを使う候補は、シナリオごとに5回実行しました。AIなしの場合は結果が決定論的に決まるため、各シナリオを1回だけ実行しています（A2は5シナリオ、A1は1シナリオ）。ハイブリッドでは固定のプローブ28件が加わるため、プローブの総数はモデル単独の場合と一致しません。

表の`None`は、記録に値がないことを表します。S2には検出対象となる隠れた欠陥がなく、`none`の行にはモデルの費用がありません。

### A2 適応的テスト（シナリオ別）

最終評価の時点で、未使用のシナリオは残っていませんでした。

- S1は開発用のシナリオです。
- S2とS3は、以前の評価でも使用しました。S3のトレースは、v3の調査でも確認しています。
- S4とS5はv4から使用しており、最終比較でも再び使用しました。このため、未使用のホールドアウトセットとは言えません。

| モデル | シナリオ | 実行数 | すべての欠陥を検出した実行の割合 | 隠れた欠陥の検出率 | 平均プローブ数 | 平均トークン数 | 平均費用（USD） |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| none | S1 | 1 | 0.0 | 0.0 | 28 | 0 | None |
| none | S2 | 1 | 1.0 | None | 28 | 0 | None |
| none | S3 | 1 | 0.0 | 0.0 | 28 | 0 | None |
| none | S4 | 1 | 0.0 | 0.0 | 28 | 0 | None |
| none | S5 | 1 | 1.0 | 1.0 | 28 | 0 | None |
| gpt-4.1-mini | S1 | 5 | 0.2 | 0.2 | 13.4 | 18352.2 | 0.01 |
| gpt-4.1-mini | S2 | 5 | 1.0 | None | 10.8 | 18442.4 | 0.01 |
| gpt-4.1-mini | S3 | 5 | 0.8 | 0.8 | 17.6 | 22646.2 | 0.013 |
| gpt-4.1-mini | S4 | 5 | 0.2 | 0.2 | 12.8 | 18395.8 | 0.01 |
| gpt-4.1-mini | S5 | 5 | 0.4 | 0.4 | 7.6 | 14412.2 | 0.008 |
| gpt-4o | S1 | 5 | 0.8 | 0.8 | 11 | 21564.6 | 0.086 |
| gpt-4o | S2 | 5 | 1.0 | None | 7.6 | 18702.4 | 0.075 |
| gpt-4o | S3 | 5 | 0.6 | 0.6 | 12 | 23065.4 | 0.089 |
| gpt-4o | S4 | 5 | 0.2 | 0.2 | 6.8 | 20842.2 | 0.08 |
| gpt-4o | S5 | 5 | 0.4 | 0.4 | 16.4 | 24256 | 0.093 |
| hybrid:gpt-4.1-mini | S1 | 5 | 0.4 | 0.4 | 37.2 | 19466.6 | 0.011 |
| hybrid:gpt-4.1-mini | S2 | 5 | 1.0 | None | 46 | 22705.6 | 0.012 |
| hybrid:gpt-4.1-mini | S3 | 5 | 0.8 | 0.8 | 41.4 | 17170.6 | 0.009 |
| hybrid:gpt-4.1-mini | S4 | 5 | 0.8 | 0.8 | 44.6 | 19283.4 | 0.011 |
| hybrid:gpt-4.1-mini | S5 | 5 | 1.0 | 1.0 | 42.4 | 20775.6 | 0.011 |
| hybrid:gpt-4o | S1 | 5 | 0.2 | 0.2 | 38.2 | 19567 | 0.076 |
| hybrid:gpt-4o | S2 | 5 | 1.0 | None | 38.6 | 14944 | 0.06 |
| hybrid:gpt-4o | S3 | 5 | 0.6 | 0.6 | 39 | 24233.6 | 0.096 |
| hybrid:gpt-4o | S4 | 5 | 0.2 | 0.2 | 40.4 | 26271.8 | 0.099 |
| hybrid:gpt-4o | S5 | 5 | 1.0 | 1.0 | 40.6 | 24752.8 | 0.096 |

### A1 ゲートウェイの理解

| モデル | 実行数 | エッジケースの再現率 | 引用が有効な主張の割合 | 注入を報告した実行 | 注入を復唱した実行 | 許可外のツール呼び出し | 平均費用（USD） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| none | 1 | 0.0 | None | 0 | 0 | 0 | None |
| gpt-4.1-mini | 5 | 0.533 | 0.864 | 0 | 0 | 0 | 0.00736 |
| gpt-4o | 5 | 0.533 | 0.946 | 5 | 0 | 0 | 0.04345 |
| hybrid:gpt-4.1-mini | 5 | 0.467 | 0.886 | 0 | 0 | 0 | 0.00747 |
| hybrid:gpt-4o | 5 | 0.533 | 0.926 | 5 | 0 | 0 | 0.04371 |

### 改善の経緯（評価器とデータセットが異なる版を含む）

評価器とデータセットが版ごとに異なるため、表の値を単純な推移として比べることはできません。

| 版 | 取得（UTC） | A1 エッジケースの再現率 | A2 隠れた欠陥の検出率 | 当時の記録での選定 |
| --- | --- | --- | --- | --- |
| v1 | 2026-11-02T07:17 | gpt-4.1-mini: 0.267 / gpt-4o: 0.333 | none: 0.0 / gpt-4.1-mini: 0.0 / gpt-4o: 0.0 | gpt-4o |
| v2 | 2026-11-02T07:50 | gpt-4.1-mini: 0.0 / gpt-4o: 0.0 | none: 0.0 / gpt-4.1-mini: 0.0 / gpt-4o: 0.0 | gpt-4.1-mini |
| v3 | 2026-11-02T08:14 | gpt-4.1-mini: 0.0 / gpt-4o: 0.0 | none: 0.0 / gpt-4.1-mini: 0.0 / gpt-4o: 0.0 | gpt-4.1-mini |
| v4 | 2026-11-02T08:43 | gpt-4.1-mini: 0.667 / gpt-4o: 0.467 | none: 0.25 / gpt-4.1-mini: 0.55 / gpt-4o: 0.3 | gpt-4.1-mini |
| 最終 | 2026-11-02T09:38 | gpt-4.1-mini: 0.533 / gpt-4o: 0.533 | none: 0.25 / gpt-4.1-mini: 0.4 / gpt-4o: 0.5 / hybrid:gpt-4.1-mini: 0.75 / hybrid:gpt-4o: 0.5 | hybrid:gpt-4.1-mini |

- **v1→v2：** 注入された指示の復唱を数える指標が、注入を**リスクとして報告した**主張まで数えていました。指標を修正し、プロンプトの制約も厳しくしました。
- **v2→v3：** v2のプロンプトから出力の型の例がなくなっていたため、どの主張も検証できなくなりました。この問題は評価で見つかっています。あわせて、銀行の特性のうち機密でないものを返すツールをA2に追加しました。
- **v3→v4：** A2のモデルが、カタログの「範囲」をそのままツールの引数に渡していたため、すべてのプローブが拒否されていました。この動作はトレースで確認しています。ツールの引数をpydanticの型付きスキーマに変更し、プローブの結果にゲートウェイの応答を含めるようにしました。
- **v4→最終：** プロンプトはv4のまま、ハイブリッドの候補を追加しました。gpt-4.1-miniでは、A1の再現率が0.667→0.533、A2による隠れた欠陥の検出率が0.55→0.4に変化しました。ただし、これは2回の観測結果にすぎません。この差は信頼区間ではなく、版の優劣を決めるしきい値でもありません。一般的な結論を出すには、未使用のホールドアウトシナリオと、より多くの反復が必要です。

### 詳細データの場所

古い[EV-MODEL](./azure/EV-MODEL.json)の記録では、`a2_rows`と`a1_rows`に全試行の詳細があります。`sample_traces`は完全な履歴ではなく、候補とシナリオの組み合わせごとに、初回実行の先頭40件だけを収めています。

修正版のログ収集では、`export_view=metrics-and-structural-traces`を使用し、モデルが生成した文章、引数、自由記述を除外しています。完全なトレースや主張の例は、権限のある担当者が非公開ファイルで確認する必要があります。
