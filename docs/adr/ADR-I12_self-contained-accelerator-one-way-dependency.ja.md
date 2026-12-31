# ADR-I12 アクセラレーターを自己完結させ、依存を一方向に限る

[English](./ADR-I12_self-contained-accelerator-one-way-dependency.md) | 日本語

| 項目 | 内容 |
| --- | --- |
| 状態 | 設計採用。ローカルで実装済み（CIで強制）、未公開 |
| 初版／改訂 | 2026-11-25／2026-12-11（未提出のブログ原稿を`accelerator/`の外へ移動） |
| 関連 | ADR-I11、C01 |

verigateツールキットを収めた`accelerator/`を変更する技術者や、公開を計画する方に向けて、依存関係の境界と確認方法を説明します。ファクトリーはverigateに依存しますが、verigateはファクトリーに一切依存しません。このことは、CIでディレクトリを別の場所にコピーし、単独で動かして確かめています。独立したリポジトリとしては公開していません。

## 背景と選択肢

[ADR-I11](./ADR-I11_declarative-oracle-and-domain-packs.ja.md)で、エンジンを`accelerator/`に置きました。コードはそろっていましたが、次の理由から、ディレクトリ単独では使えませんでした。

- READMEが、ホスト側プロジェクトの`make`ターゲットとリンクに依存していた。
- ホワイトペーパーとブログ原稿が`docs/submission/`にあった。
- `verigate demo`の既定のパスが`accelerator/packs`だった。コピーしたディレクトリでは、テストは成功したが、デモは`FileNotFoundError`になった（2026-11-25に測定）。
- すべての証拠を、`factory`を必要とする`tools/accelerator_eval.py`で作成していた。

このため、ツールキットだけを公開することも再利用することもできませんでした。ファクトリーをパッケージし直しただけでは、独立した貢献とは認められません。

| 選択肢 | 判断 |
| --- | --- |
| 境界を文書で説明するだけ | 不採用。依存関係が見えないまま残り、いつの間にか元に戻る |
| すぐに独自のリポジトリへ移し、固定したGitリビジョンに依存する | 現時点では選択しない。公開は作者が判断することで、承認が必要。先に2つ目のリポジトリを作ると、固定したワークスペースとCIが複雑になる |
| **本リポジトリ内の自己完結したディレクトリ。テストと、コピーしたディレクトリでのCI実行によって強制し、`git subtree split`で切り出せるようにする** | 採用 |

## 決定

[共通の不変条件](./README.ja.md#共通の不変条件)のうち、一方向の依存という境界は、この記録で定めます。

`accelerator/`には、コード、3つのパック、文書（README、ホワイトペーパー、設定ガイドと検証ガイド）、テスト、証拠を置きます。`factory`と`tools`のimportは禁止し、親ディレクトリのパスも記述しません。

境界はテストで強制します。`accelerator/tests/test_standalone.py`は、ホスト側のimport、ソースコード中の`accelerator/`のパス、ディレクトリの外に出るリンク、ホスト側プロジェクトや審査に関する文言を拒否します。2つのガイドに記載したすべてのコマンドとPythonブロックも実行します。

証拠の作成元は2つあります。

- `verigate evaluate`は、VG-DERIVED、VG-MUTATION、VG-PORTABILITYを決定論的に再生成します。`--check`を付けると、内容が古い場合に失敗します。
- ホスト側がなければ作成できない記録は、EV-PARITY、EV-DERIVED、EV-MUTATION、EV-PORTABILITY、EV-ORACLE、EV-MODEL、EV-ACCESS-CLOUDです。バイト単位で同一のコピーを、`PROVENANCE.json`とともに`accelerator/evidence/case-study/`に置いています。更新には`tools/accelerator_eval.py --sync-case-study`を使い、`tests/test_accelerator_boundary.py`で照合します。

単独で動くことは、`make ci-test`とCIに組み込んだ`make accelerator-standalone`で検査します。`accelerator/`だけを空のディレクトリにコピーし、`uv.lock`で固定した版をインストールしてから（`uv export --package verigate`）、テスト、2つのデモ、`verigate evaluate --check evidence`を実行します。

汎用性を試すための3つ目のドメインが`api_v2`（Customer API v1 → v2）で、エンジンの完成後に書きました。層の名前と観測のキーは新しく、参加者ごとの設定もあります。再送の層とgoldenファイルはありません。

ホスト固有の対応付けと、ブログ原稿などの未公開の原稿は、ディレクトリの外に置きます。`accelerator/docs/`は、トップレベルの`docs/`の構成には含まれません。

## 結果と検証

次の結果は、2026-11-25に、合成データを使ってローカルで測定したものです。

コピーしたディレクトリは単独で動きました。本リポジトリの外で、36件のテスト、2つのデモ、証拠の検査に合格し、所要時間は約2分20秒でした。

エンジンは`api_v2`にもそのまま使えました。ローダー、言語、エンジン、アダプター、導出は変更していません。新しいパックを加えたことで、`leaf_sensitivity`にハードコードされた観測のキーが1つ見つかったため、引数で指定する形に変えました。

`api_v2`でも、導出ケースの効果を確認できました。

- 手書きのケースでは、意図的に仕込んだ3つの欠陥をすべて見逃しますが、導出した52件のうち7件で検出できます。
- 変異の検出率は、0.500から0.878に上がります。
- 正しいビルドでも、誤ったテナント設定で判定すると、12件中8件が不合格になります。

一方、次の負担が生じます。

- コア、パック、例のどれかを変更すると、VGの証拠を再生成する必要がある。
- 事例研究のコピーを同期する必要があり、約280 KBが重複する。
- CIの所要時間が約2分延びる。

独立したリポジトリとしての公開と、第三者が書くパックは未実証です。この記録を最後に改訂した時点では、verigateによるオラクルのAzureでの実行も未実証でした。その後、決済のオラクルは2026-12-12にAzureで動作しています（ADR-I11）。

## 再評価の条件と根拠

- 公開の方法が決まった場合に見直します。verigateを独自のリポジトリへ移すなら、ファクトリーは公開済みの固定した版に依存させ、ワークスペースのメンバーと同期の仕組みは外します。
- 事例研究のコピーを同期する費用が、得られる効果を上回る場合は、コピーを置くこと自体を再評価します。

根拠：

- [アクセラレーターのREADME 11章](../../accelerator/README.ja.md#11-事例研究との関係)、[アクセラレーターの証拠](../../accelerator/evidence/README.ja.md)、[検証ガイド](../../accelerator/docs/verification.ja.md)
- [accelerator_standalone.sh](../../scripts/accelerator_standalone.sh)、[test_standalone.py](../../accelerator/tests/test_standalone.py)、[test_accelerator_boundary.py](../../tests/test_accelerator_boundary.py)
- Git documentation, `git subtree` (contrib). <https://github.com/git/git/blob/master/contrib/subtree/git-subtree.adoc>
