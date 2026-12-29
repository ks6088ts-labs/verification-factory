# ADR-I12 アクセラレーターを一方向の依存で自己完結させる

[English](./ADR-I12_self-contained-accelerator-one-way-dependency.md) | 日本語

| 項目 | 値 |
| --- | --- |
| 状態 | 設計採用・ローカル実装（CIで強制）、未公開 |
| 初版・改訂 | 2026-11-25／2026-12-11（未提出のブログ原稿を`accelerator/`の外へ移動） |
| 関連 | ADR-I11、C01 |

verigateツールキットを収めた`accelerator/`を変更する技術者、またはその公開を計画する人のための記録である。ファクトリーはverigateに依存し、verigateはファクトリーの何にも依存しない。CIは、このディレクトリを別の場所へ複製して単独で動かし、そのことを確かめる。別のリポジトリとしては公開していない。

## 背景と選択肢

[ADR-I11](./ADR-I11_declarative-oracle-and-domain-packs.ja.md)は、エンジンを`accelerator/`に置いた。コードはそろっていたが、このディレクトリを単独では使えなかった。

- READMEが、ホストのプロジェクトの`make`ターゲットとリンクに頼っていた。
- 論文とブログ原稿は`docs/submission/`にあった。
- `verigate demo`の既定のパスは`accelerator/packs`だった。複製したディレクトリは試験に通ったが、デモは`FileNotFoundError`になった（2026-11-25に測定）。
- 証拠はすべて、`factory`を必要とする`tools/accelerator_eval.py`が作っていた。

そのため、ツールキットだけを公開することも再利用することもできなかった。ファクトリーを包み直しただけでは、別の貢献にはならない。

| 選択肢 | 判断 |
| --- | --- |
| 境界を文書で説明するだけ | 不採用。依存は見えないまま残り、いつの間にか元に戻る |
| すぐに独自のリポジトリへ移し、固定したGitリビジョンに依存する | 現時点では不選択。公開は作者の判断であり、承認が要る。先に2つ目のリポジトリを作ると、固定したワークスペースとCIが複雑になる |
| **本リポジトリ内の自己完結したディレクトリ。試験と、複製したディレクトリのCI実行で強制し、`git subtree split`で切り出せる** | 採用 |

## 決定

[共通の不変条件](./README.ja.md#共通の不変条件)のうち、一方向の境界をこの記録が定める。

**ディレクトリの中身。** `accelerator/`は、コード、3つのパック、文書（README、論文、設定ガイドと検証ガイド）、試験、証拠を持つ。`factory`も`tools`もimportせず、親のパスも書かない。

**試験による強制。** `accelerator/tests/test_standalone.py`は、ホストのimport、ソースコード中の`accelerator/`のパス、ディレクトリの外へ出るリンク、ホストのプロジェクトや審査に関する文言を拒否する。2つのガイドにあるすべてのコマンドとPythonブロックも実行する。

**証拠の出どころは2つある。**

- `verigate evaluate`は、VG-DERIVED、VG-MUTATION、VG-PORTABILITYを決定論的に再生成する。`--check`を付けると、古くなっていれば失敗する。
- ほかの記録にはホストが要る。EV-PARITY、EV-DERIVED、EV-MUTATION、EV-PORTABILITY、EV-ORACLE、EV-MODEL、EV-ACCESS-CLOUDである。`accelerator/evidence/case-study/`に、バイト単位で同一の複製を`PROVENANCE.json`とともに置く。`tools/accelerator_eval.py --sync-case-study`で更新し、`tests/test_accelerator_boundary.py`で照合する。

**単独で動くことの検査。** `make accelerator-standalone`は、`make ci-test`とCIに含まれる。`accelerator/`だけを空のディレクトリへ複製し、`uv.lock`で固定した版をインストールする（`uv export --package verigate`）。続いて、試験、2つのデモ、`verigate evaluate --check evidence`を実行する。

**汎用性を試す3つ目のドメイン。** `api_v2`（Customer API v1 → v2）は、エンジンの完成後に書いた。層の名前と観測のキーが新しく、参加者ごとの設定がある。再送の層とgoldenファイルはない。

**外に置くもの。** ホスト固有の対応付けと、ブログ原稿などの未公開の原稿は、ディレクトリの外に置く。`accelerator/docs/`は、トップレベルの`docs/`の構成に含まれない。

## 結果と検証

次の結果は、2026-11-25に、合成データを使ってローカルで測定した。

**複製は単独で動く。** 本リポジトリの外で、36件の試験、2つのデモ、証拠の検査に合格した。所要時間は約2分20秒だった。

**エンジンは`api_v2`にもそのまま使えた。** ローダー、言語、エンジン、アダプター、導出を変える必要はなかった。新しいパックによって、`leaf_sensitivity`にハードコードされた観測のキーが1つ見つかり、引数に変えた。

**ここでも、導出ケースに効果があった。**

- 手書きのケースは、3つの仕込んだ欠陥をすべて見逃す。導出した52件のうち7件が、それらを捉える。
- 検出率は0.500から0.878に上がる。
- 正しいビルドでも、誤ったテナント設定で判定すると、12件中8件が不合格になる。

**負担。**

- コア、パック、例のどれかを変えると、VGの証拠を再生成する必要がある。
- 事例研究の複製を同期する必要があり、約280 KBが重複する。
- CIが約2分延びる。

**未実証。** 別リポジトリとしての公開と、第三者が書くパック。この記録を最後に改訂した時点では、verigateによるオラクルのAzureでの実行も未実証だった。その後、決済のオラクルは2026-12-12にAzureで動いた（ADR-I11）。

## 再評価・根拠

- **公開の方法が決まった場合。** verigateを独自のリポジトリへ移すなら、ファクトリーは公開・固定された版に依存する。ワークスペースのメンバーと同期は外す。
- **事例研究の複製を同期する費用が、それで守れるものを上回る場合。** 複製を再評価する。

根拠：

- [アクセラレーターのREADME 11章](../../accelerator/README.ja.md#11-事例研究との関係)、[アクセラレーターの証拠](../../accelerator/evidence/README.ja.md)、[検証ガイド](../../accelerator/docs/verification.ja.md)
- [accelerator_standalone.sh](../../scripts/accelerator_standalone.sh)、[test_standalone.py](../../accelerator/tests/test_standalone.py)、[test_accelerator_boundary.py](../../tests/test_accelerator_boundary.py)
- Git documentation, `git subtree` (contrib). <https://github.com/git/git/blob/master/contrib/subtree/git-subtree.adoc>
