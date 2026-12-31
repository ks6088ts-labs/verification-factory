# Q09 テスト手法、LLMの評価、準備完了の証拠

[English](./Q09_testing_and_llm_evaluation.md) | 日本語

テスト手法の比較、言語モデルによるテストの選択と判定、多数の関係者の準備状況の判断について、公開された研究と報告を調べたノートです。本プロジェクトの結果と一致する点だけでなく、食い違う点もまとめています。

調べた文献は、今回の比較の組み立て方を支持しています。具体的には、無作為な選択を基準に置くこと、試験数をそろえること、規則を事前に決めること、判定を規則に任せることです。一方、「AIのほうがテストに優れている」とも「劣っている」とも一般化はできません。公開された結果は両方向に分かれており、今回の比較は、指針が求める反復回数にも届いていません。

内容は2026-12-31時点のものです。本プロジェクトの結果は[証拠索引](../evidence/README.ja.md)に、モデルに関する判断は[ADR-I03](../adr/ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.ja.md)にあります。

## 出典と確認範囲

次の出典はすべて2026-12-31に開き、ここで使う箇所を本文と照合しました。確認したのは引用箇所であり、全ページではありません。また、目的を絞って読んだもので、系統的レビューではありません。決まった手順で文献データベースを検索していないため、重要な研究が漏れている可能性があります。

| ID | 一次資料 | 報告している内容 | 示していないこと |
| --- | --- | --- | --- |
| Q09-S001 | A. Arcuri、L. Briand、[Adaptive Random Testing: An Illusion of Effectiveness](https://doi.org/10.1145/2001420.2001452)、ISSTA 2011（[著者版](https://cms.simula.no/sites/default/files/publications/Simula.approve.48.pdf)） | 変異を加えた3,727のプログラムで比較。テスト数を少数に固定すると、改良した手法は無作為テストをわずかに上回るだけで、手法自体の計算時間を含めると非常に効率が悪い | 言語モデルに関すること |
| Q09-S002 | A. Arcuri、L. Briand、[A Hitchhiker's Guide to Statistical Tests for Assessing Randomized Algorithms in Software Engineering](https://cms.simula.no/sites/default/files/publications/Simula.simula.670.pdf)、Simula報告書2011-13。後にSTVR 24(3)、2014に掲載 | p値だけでなく、効果量と信頼区間を報告する。可能なら1対象につき1,000回実行し、時間が足りない場合は最低10回として対象を増やす | 反復の少ない、対応のある欠陥データに適した検定 |
| Q09-S003 | G. Kleesほか、[Evaluating Fuzz Testing](https://arxiv.org/abs/1808.09700)、CCS 2018 | 調べた32本の論文すべてで、評価方法に問題があった。著者らは1つの構成につき30回以上試行した。実行の途中で優劣が入れ替わることがあり、短い実行は誤解を招きうる | 優劣の入れ替わりが、ほかの場面でも同じ時点で起きること |
| Q09-S004 | M. Schäferほか、[An Empirical Evaluation of Using Large Language Models for Automated Unit Test Generation](https://arxiv.org/abs/2302.06527)、IEEE TSE 2024 | npmの25パッケージで、GPT-3.5-turboが作ったテストの命令網羅率は中央値70.2%、フィードバック型の既存ツールは51.3%。別のモデルではやや劣る結果になった | 実際の欠陥の検出 |
| Q09-S005 | N. Alshahwanほか、[Automated Unit Test Improvement using Large Language Models at Meta](https://arxiv.org/abs/2402.09171)、FSE 2024 | ある評価では、生成したテストの75%がビルドに成功し、57%が安定して合格し、25%が網羅率を上げた。残りは自動の選別で捨てる | 無作為な選択との比較 |
| Q09-S006 | C. Fosterほか、[Mutation-Guided LLM-based Test Generation at Meta](https://arxiv.org/abs/2501.12862)、FSE 2025 | 10,795クラスから571件のテストを生成。技術者は、レビューしたテストの73%を受け入れた。行の網羅率だけを基準にしていたら、277件は失われていた | 基準となる手法との統制された比較 |
| Q09-S007 | G. Wangほか、[Mutation-Guided Unit Test Generation with a Large Language Model](https://arxiv.org/abs/2506.02954)、プレプリントv5、2025 | 小さなJavaプログラムの2組で、変異の検出率は89.5%と89.1%、探索型ツールのEvoSuiteは69.5%と58.9%。一方の組では、網羅率はEvoSuiteのほうが高かった | テスト数をそろえた比較、大きなシステムでの結果 |
| Q09-S008 | A. Abdullinほか、[Test Wars](https://arxiv.org/abs/2501.10200)、プレプリント、2025 | Javaの実際のバグ136件を各ツール10回ずつ試したところ、GPT-4oを使うツールは1件も再現できなかった。EvoSuiteは5.88%、記号実行のKexは7.35%を再現した。LLMのツールは網羅率でも劣ったが、ミューテーションスコアでは上回った | 後のモデルやほかの課題でも同じ結果になること |
| Q09-S009 | E. T. Barrほか、[The Oracle Problem in Software Testing: A Survey](https://doi.org/10.1109/TSE.2014.2372785)、IEEE TSE 41(5)、2015 | 正しい動作と誤った動作を見分けることは独立した問題であり、テストをどこまで自動化できるかを制約する | 特定の規則に漏れがないこと |
| Q09-S010 | L. Zhengほか、[Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685)、NeurIPS 2023 | チャットの回答の比較では、性能の高いモデルの判断が80%を超える割合で人と一致する。一方、提示順、文章の長さなどによる偏りもある | ソフトウェアの出力に対する判定 |
| Q09-S011 | S. Ouyangほか、[An Empirical Study of the Non-determinism of ChatGPT in Code Generation](https://arxiv.org/abs/2308.02828)、ACM TOSEM 2025 | 829問で調査。既定の設定では、どの2つの回答もテスト出力が一致しなかった課題の割合が、データセットにより47.56〜75.76%だった。温度を0にするとばらつきは減るが、なくならない | 現在のモデルのばらつき |
| Q09-S012 | R. Justほか、[Are Mutants a Valid Substitute for Real Faults in Software Testing?](https://doi.org/10.1145/2635868.2635929)、FSE 2014（[著者版](https://www.cs.ubc.ca/~rtholmes/papers/fse_2014_just.pdf)） | 5つのJavaプログラムの実際の欠陥357件を調査。73%では人工的な誤りが代わりとして役立ち、27%では役立たなかった | 本プロジェクトで生成した欠陥が、実際の欠陥に似ていること |
| Q09-S013 | M. Papadakisほか、[Are Mutation Scores Correlated with Real Fault Detection?](https://doi.org/10.1145/3180155.3180183)、ICSE 2018（[著者版](https://mpapad.github.io/publications/pdfs/ICSE2018.pdf)） | テストの数をそろえると、変異の検出率と実際の欠陥の検出との相関は弱い | 人工的な誤りが役に立たないこと |
| Q09-S014 | FCA、[Final Notice: TSB Bank plc](https://www.fca.org.uk/publication/final-notices/tsb-bank-plc-2022.pdf)、2022年12月20日 | 4.200〜4.205項：性能試験は、2つあるデータセンターの一方だけで行われた。最終報告書にはその記載があったが、報告書にも2ページの要約にも、それに伴うリスクは書かれていなかった。承認した各部門はリスクを知らず、試験の完了を確認する担当の変更も、取締役会へ明確には伝えられなかった | 証拠が改善されていれば、それだけで障害を防げたこと |
| Q09-S015 | 全銀ネット、NTTデータ、[全国銀行データ通信システムの障害について](https://www.zengin-net.jp/announcement/pdf/announcement_20231201.pdf)、2023年12月1日 | 14の金融機関が新しい接続機器へ移行し、10の金融機関で機器が停止した。変更を加えていないテーブルは直接確認されておらず、本番に近い試験のバリエーションも不足していた | 別のテスト手法なら発見できたこと |
| Q09-S016 | ECB、[Eurosystem reschedules start of renewed wholesale payment system](https://www.ecb.europa.eu/press/pr/date/2022/html/ecb.pr221020~432ea01228.en.html)、2022年10月20日 | 利用者が安定した環境で試験を終える時間を確保するため、開始を2022年11月から2023年3月に延期した | どのテスト手法が不足していたか |

## 今回の比較と文献の関係

本プロジェクトの数値は、[EV-HOLDOUT](../evidence/azure/EV-HOLDOUT.20261231.json)と[EV-ANALYSIS](../evidence/local/EV-ANALYSIS.json)によるものです。

| 論点 | 出典 | 本プロジェクトの結果 | 一致するか |
| --- | --- | --- | --- |
| 無作為な選択は手ごわい比較相手になる | S001 | 約60件の試験で、無作為な選択は20件の欠陥の89%を見つける | 一致する。この基準がなければ、エージェントの95%は大きな成功に見えてしまう |
| 予算によって優劣が入れ替わる | S003 | 追加の試験が33件までは、ほぼ全区間で無作為な選択が同等以上。34件目からはエージェントが上回り続ける | 一致する。1つの予算での1つの数値では、この変化が見えない |
| 結果はモデルに左右される | S004 | 同じ欠陥で、あるモデルは95%、別のモデルは8% | 方向は一致する。差の大きさは、この課題に固有のもの |
| 効果とその不確かさを報告する | S002 | 差は5.7ポイント、95%区間は0.7〜10.8 | 従っている。ただし、区間は実行後に計算した |
| 十分な回数を繰り返す | S002、S003 | 欠陥20件に対して各3回 | **満たしていない。** 指針は1対象につき最低10回を求め、ファジングの研究では30回実行している |
| LLMのテストと既存ツールの比較 | S004とS007は有利。S008は、網羅率と実際のバグで不利、ミューテーションスコアで有利 | 仕様から導いた試験を上回るが、無作為な選択を上回るとは示せていない | 文献と同じく、結果は分かれる。課題も指標も異なるため、どの研究も今回の結果を裏付けたり否定したりするものではない |
| 人工的な欠陥で実際の欠陥を代替する | S012、S013 | 20件の欠陥は、すべて作者が書いたツールで生成した | 不明。試験数をそろえたことで既知のゆがみを1つ除けたが、この問題は残る |

## 設計と文献の関係

- 判定をモデルに任せないこと：S009は、判定が独立した問題であることを説明しています。S010とS011は、判定者としてのモデルに偏りが生じうることと、実行のたびに答えが変わりうることを示しています。ただし、モデルが常に悪い判定者だという意味ではありません。S010では、チャットの回答について80%を超える一致が報告されています。監査人が後から再現する必要のある判定では、規則を書ける範囲で規則を使うほうが安全です。
- 試験の限界を、判断する人まで伝えること：S014は、実際の移行で起きた伝達の失敗を記録しています。試験が限定的だったことは報告書に書かれていましたが、要約はリスクに触れず、承認した人は知りませんでした。本プロジェクトの12月12日の失敗も同じ種類のものです。完了していない実行が要約から抜け落ち、承認が通りました（[検証計画](../validation.ja.md#第2回2026-12-12)）。ただし、規模も影響も比較になりません。
- 変更していない部分も確認すること：S015は、変更のない依存関係も試験するという要求を裏付けています。
- 待つという判断を可能にすること：S016では、利用者の試験が終わっていないことを理由に日程を変更しています。Unknownのような状態は、こうした状況に早く気づくためのものです。実際に早く気づけるかどうかは、まだ示せていません。

## Azureの構成要素

次のMicrosoft Learnのページは、2026-12-31に開いて確認しました。いずれも製品の説明であり、デプロイした環境で正しく使われていることを示すものではありません。その確認結果は[証拠索引](../evidence/README.ja.md)にあります。

| ID | ページ | 使用した記述 |
| --- | --- | --- |
| Q09-V01 | [Jobs in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/jobs) | ジョブはイベントをきっかけに起動でき、失敗したレプリカを設定した回数まで再試行する。処理が必ず1回だけ実行されるという保証ではない |
| Q09-V02 | [Managed identities in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity) | アプリは、資格情報を保存せずに固有のIDを使える。権限を正しく設定する必要は残る |
| Q09-V03 | [Restore a database from a backup](https://learn.microsoft.com/en-us/azure/azure-sql/database/recovery-using-backups?view=azuresql) | 復元すると新しいデータベースが作られる。既存のデータベースは上書きできない |
| Q09-V04 | [What is a private endpoint?](https://learn.microsoft.com/en-us/azure/private-link/private-endpoint-overview) | プライベートエンドポイントを作るだけでは、公開アクセスは閉じない。別途、無効にする必要がある |
| Q09-V05 | [Deployment types for Foundry Models](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/deployment-types) | Data Zoneの処理は、米国、EU、アジア太平洋のいずれかの範囲に留まる。アジア太平洋のゾーンは複数のリージョンを含み、1つの国には限定されない |
| Q09-V06 | [Azure Policy: deny effect](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deny) | 条件に合う作成や更新の要求は403で拒否される。既存のリソースは、非準拠と表示されるだけである |

## まだ分かっていないこと

- 欠陥ごとの実行を10回以上にした場合、別の種類の欠陥を使った場合、実際の移行で生じた欠陥を使った場合にも、同じ結果になるか。
- 電文の変換を対象に、LLMのエージェントと無作為な選択を同じ試験数で比べた研究があるか。今回読んだ範囲では見つからなかった。
- エージェントの結果が、プロンプトと、作者が用意した試験の種類の一覧にどの程度依存しているか。
