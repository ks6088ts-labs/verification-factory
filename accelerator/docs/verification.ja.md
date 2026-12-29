# verigateで新しいドメインを検証する

[English](./verification.md) | 日本語

このガイドは、パックを書き終え、その結果を信頼してよいかを判断する人のための手順である。次の3つの問いに答える。

- エンジンを変えずに、ツールキットで自分のドメインを判定できるか。
- オラクル（合否を判定するパックとエンジン）とテストスイートは、実際の欠陥を見つけるのに十分か。
- AIエージェントは、仕様から導いた試験ケースが見つけるものより多くを見つけるか。

手順は順番どおりに進める。どの手順にも、目的、実行するコマンド、表示されるはずの結果を書いてある。最後に合格基準と、残す記録を示す。末尾の[合格基準のまとめ](#合格基準のまとめ)は、確認用の一覧として使える。

例には、同梱の合成の顧客APIパック[packs/api_v2](../packs/api_v2/pack.json)と、その例のシステムを使う。このシステムには、正しいビルド`v2-1.0`と、3つの欠陥を仕込んだビルド`v2-0.9`がある。パックは自分のものに、例のシステムは自分の試験の実行役に置き換えて読む。キーとコマンドの説明は[設定ガイド](./configuration.ja.md)にある。

コマンドはすべてツールキットのルートディレクトリで実行し、`$OUT`には一時ディレクトリを設定する。ツールキットの試験も、このガイドにあるすべての`verigate`コマンドとPythonのブロックを同じ方法で実行する。

## 0. 前提

- **ツールキット。** Python 3.13と、インストールしたツールキットが必要である。ツールキットのルートディレクトリで`pip install -e ".[test]"`を実行する（または同等の`uv pip install`）。
- **合意した規則。** IDを付けた文で書き、名前のある**規則の所有者**と合意してある。手順2では仕様についての問いが出てくる。答えられるのは規則の所有者だけである。規則の所有者がいなければ、始めてはならない。
- **それらの規則を表したパック。** まだなければ、先に[作成ガイド](./authoring.ja.md)で書く。
- **システムの2つのビルド。** **参照ビルド**は正しいと考えているもの、**候補ビルド**は検証したいものである。どちらも自分の環境で動かす。verigateは、それらが出力したものを判定するだけである。

## 1. パックを検証する

まず、verigateがパックを読み込めることを確かめる。

```bash
verigate validate packs/api_v2
```

`"valid": true`と表示されるはずである。このときローダーは、すべての検査が宣言済みの規則を引用していることと、パックに未知のキーがないことを確かめ終えている。

**合格基準：** パックが妥当である。

**記録：** 出力の`pack_id`、`version`、`sha256`。以後のどの結果についても、どの規則で判定したかをこの3つで特定できる。

## 2. 境界スイートを導き、参照ビルドで実行する

候補を試す前に、この手順でパックと仕様を試す。verigateが各入力項目の境目のケースを導く。正しいと考えているビルドは、それに合格しなければならない。

```bash
verigate derive packs/api_v2 --out "$OUT/derived.jsonl"
verigate simulate api --build v2-1.0 --cases "$OUT/derived.jsonl" --out "$OUT/reference-derived.jsonl"
verigate judge packs/api_v2 --cases "$OUT/derived.jsonl" --observations "$OUT/reference-derived.jsonl" --out "$OUT/reference-verdicts.jsonl"
```

例では、導出した52件がすべて合格し、要約には`Passed`だけが表示される。

自分のドメインでは、合格しないケースが出ることもある。その原因は、参照ビルドの欠陥か、仕様の問い（その境目での挙動を仕様が定めていないこと）のどちらかである。どのケースも規則の所有者に相談する。決済レールの事例研究では、導出したケースのうち6件が合格せず、それぞれが問いになった。スイートを合格させるために、導出したケースを削除してはならない。

**合格基準：** 導出したケースがすべて参照ビルドで合格する。*または*、合格しないケースをすべて規則の所有者に相談し、欠陥か問いかに分類してある。

**記録：** 問いと、規則の所有者の答え。答えはたいてい、次のパックの版で新しい規則か新しい拒否コードになる。

## 3. 候補ビルドで、手書きのスイートと導出スイートを比べる

ここで、検証したいビルドを判定する。手書きのケースで1回、導出したケースで1回判定する。両者を比べると、手書きのケースでは見えないものもわかる。

```bash
verigate simulate api --build v2-0.9 --cases packs/api_v2/cases.jsonl --out "$OUT/candidate-hand.jsonl"
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/candidate-hand.jsonl"
verigate simulate api --build v2-0.9 --cases "$OUT/derived.jsonl" --out "$OUT/candidate-derived.jsonl"
verigate judge packs/api_v2 --cases "$OUT/derived.jsonl" --observations "$OUT/candidate-derived.jsonl"  # exit 1: 仕込んだ欠陥を検出
```

例では、ビルドに欠陥があるのに、手書きの12件はすべて合格する。導出スイートでは、3つの規則で7件が不合格になる。最後のコマンドが終了コード1で終わるのは、このためである。

**合格基準：** 候補ビルドが両方のスイートに合格する。それまでは、手書きのスイートの結果がどうであっても、準備はできていない。

**記録：** 不合格になった規則のIDと項目。この組を*欠陥の署名*と呼ぶ。署名は決定論的で、誰が、または何がケースを選んだかに左右されない。そのため、実行をまたいで比べられる。

## 4. 参加者ごとに、その参加者の設定で判定する

試験の期待値が誤っていれば、正しいビルドも不合格になる。この手順では、それがどう見えるかを確かめる。知っておけば、製品の欠陥として報告する前に気づける。

例は、姓を先に表示するテナントである。最初のコマンドは、正しいビルドがこのテナントに返すものを記録する。残りの2つは、**同じ観測ファイル**を2回判定する。1回目はテナントの設定、2回目はパックの既定の設定を使う。

```bash
verigate simulate api --build v2-1.0 --settings '{"name_order": "family_given"}' --cases packs/api_v2/cases.jsonl --out "$OUT/tenant-jp.jsonl"
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl" --settings '{"name_order": "family_given"}'
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl"  # exit 1: このテナントの設定ではない
```

ケース`A001`を見る。応答には`Sato Hana`が入っていて、このテナントには正しい。1回目の判定はこの順を期待する。2回目は既定の設定を使うので、`Hana Sato`を期待する。

| 判定 | 設定 | 結果 | 終了コード |
| --- | --- | --- | --- |
| 1回目 | テナント自身の設定 | 12件合格 | **0** |
| 2回目 | パックの既定の設定 | 8件不合格、4件合格 | **1** |

2回の判定の間で、システムの出力は変わっていない。変わったのは期待値だけである。2回目の判定は、不合格になることを確かめるための対照試験である。自分のドメインで同じような結果を見たら、製品の欠陥として報告する前に試験の設定を調べる。

**合格基準：** 各参加者の証拠を、その参加者の記録済みの設定で判定してある。

**記録：** 設定。パックの版と並べて残す。

## 5. 誰も選んでいない変異でオラクルとスイートを測る

仕込む欠陥は人が選ぶ。その人は、試験が何を探すかをすでに知っているかもしれない。ソース変異なら、この偏りを避けられる。ツールが正しいコードに小さな変更を1つずつ加え、オラクルがいくつ検出したかを数える。変更した写しを*変異*、どのケースも検出しなかった変異を*生存変異*と呼ぶ。

importできる、Pythonの正しい参照実装が必要である。1つの変異では、演算子か定数を1か所だけ変える。対象は、スイートが実行する行だけである。

```python
import inspect

from verigate import Oracle, load_pack
from verigate.examples import api_upgrade
from verigate.examples.demo import hand_cases
from verigate.mutation import run_mutation
from verigate.probes import boundary_suite

pack = load_pack("packs/api_v2")
oracle = Oracle(pack)
cases = hand_cases(pack) + boundary_suite(pack)


def suite(module):
    return [oracle.evaluate(c, api_upgrade.execute_case(c, "v2-1.0", facade_cls=module.Facade))["qualification"] for c in cases]


report = run_mutation(inspect.getsource(api_upgrade), api_upgrade.__file__, "my_mutant", suite, api_upgrade, prefix="API", scope=api_upgrade.SUT_SCOPE)
print("kill rate", report["oracle_kill_rate"], "survivors", report["survived"])
for s in report["survivors"]:
    print(s["mutant_id"], "line", s["line"], s["before"], "->", s["after"])
```

例では、検出率として0.878が表示され、生存変異が6件並ぶ。検出率とは、異常終了したものを除いた変異のうち、オラクルが検出した割合である。生存変異はすべて読み、次の4つの分類のいずれかに入れる。

| 分類 | 対応 |
| --- | --- |
| 到達できる入力の範囲では等価 | なし |
| 踏んでいない境界 | 入力モデルに項目や上限を加え、導出し直す |
| 仕様にない挙動 | 規則の所有者への仕様の問い |
| 観測されていない出力、または観測の契約 | 規則で拘束すべきかを決める |

検出率が1未満であること自体は、不合格ではない。例では、生存変異6件のうち5件は等価である。つまり、到達しうるどの入力でも、元のコードと同じ動きをする。不合格になるのは、説明のつかない生存変異がある場合である。

手書きのスイートだけでも実行する。例では検出率が0.500で、導出スイートを加えると0.878に上がる。自分のドメインで導出スイートを加えても検出率が上がらないなら、入力モデルの記述がおそらく足りない。

**合格基準：** 生存変異をすべて読み、分類し、その分類の対応を取ってある。

**記録：** 検出率と仕分けの表。

## 6. どの規則も見ていないものを挙げる

どの規則にも拘束されていない項目は、誤っていてもどのケースも不合格にしない。このコマンドは、そのような項目を見つける。受理された出力1件のリーフ（末端の値）を1つずつ変え、変えても合格するリーフを挙げる。観測ファイルは手順4のものを使う。

```bash
verigate leaves packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl" --case-id A005 --settings '{"name_order": "family_given"}'
```

例では、10個のリーフがすべて拘束されていて、`unconstrained`の一覧は空になる。

**合格基準：** 一覧が空であるか、各項目に正当な理由がある（たとえば生成された日時）。

**記録：** その理由。

## 7. オラクルを変える前に判定の一致を固定する

この手順は、既存のオラクルを置き換えるとき、パックを編集するとき、ツールキットを更新するときに行う。オラクルを変えると、変えるつもりのなかった判定まで変わることがある。それに気づけるように、幅広いケースで現在のオラクルの判定を固定し、変更後のオラクルに同じ判定を再現させる。

次のコードは手順5の続きである。すべての判定を1つのダイジェストにまとめる。ダイジェストを保存し、この比較を試験にする。

```python
import hashlib
import json


def digest(oracle, cases, observations):
    lines = [json.dumps(oracle.evaluate(c, observations[c["case_id"]]), sort_keys=True, ensure_ascii=False) for c in cases]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


observations = {c["case_id"]: api_upgrade.execute_case(c, "v2-1.0") for c in cases}
frozen = digest(oracle, cases, observations)
changed = Oracle(load_pack("packs/api_v2"))  # 実際には、新しいパックの版やツールキットのリリース
assert digest(changed, cases, observations) == frozen, "verdicts changed: review every changed group before accepting"
```

ダイジェストが等しければ、何も表示されない。異なれば、アサーションで止まる。

**合格基準：** ダイジェストが等しい。または、変わった判定がすべて、意図した規則の変更で説明でき、その変更に新しい証拠がある。試験を合格させるためだけに、固定したダイジェストを更新してはならない。

**記録：** 固定したダイジェスト。

事例研究では、宣言的エンジンが手書きのオラクルの判定7,481件をすべて再現した。置き換えたのはその後である。

## 8. ドメインにエンジンの変更が要らなかったことを確かめる

このツールキットは、エンジンがドメインに依存しないと主張している。コアの変更を必要とするパックが1つでもあれば、その主張は誤りになる。そのため、新しいドメインごとに次の点を確かめる。

1. パックのディレクトリにはデータしかない。`pack.json`、スキーマ、JSON Linesのケース、goldenのファイルである。
2. 判定のコアのファイルが1つも変わっていない。`src/verigate/`の下の`spec.py`、`expr.py`、`engine.py`、`adapters/`、`probes.py`である。始めたときのリリースに対して`git diff --stat`を実行し、出力が空であることを確かめる。
3. それ以外に変えなければならなかったもの（例のシステム、補助関数、新しい関数）を、理由とともに所見として記録してある。

**合格基準：** 1と2が成り立つ。成り立たなければ、その変更は他のコアの変更と同じように、試験を付けてレビューを受ける。

**記録：** 3の所見。

顧客APIのパックは1と2を満たした。一方で、出力リーフの補助関数に、観測のキーが1つハードコードされていることも明らかになった。これは[論文](./white-paper.ja.md#付録c-ツールキットの仕組み)に記録した。

そのうえで、エンジンを書いていない人に、別のドメインで手順1〜8を繰り返してもらう。それが移植性の本当の試験であり、このツールキットはまだそれに合格していない。

## 9. AIエージェントを、同じ予算で基準線と比べる

この手順は、試験の一部をAIエージェントに選ばせる場合に行う。問いは、もっと単純な方法が見逃すものをエージェントが見つけるかどうかである。AIを使わない2つの基準線と比べる。

- **固定の掃引。** 決まったプローブ（試験の要求）を順に試す、変わらない計画である
- **導出スイート。** 手順2で作ったものである

エージェントにはプローブ目録を渡す。要求できるプローブの一覧である。オラクルとgoldenのファイルは決して渡さない。次のコマンドは、目録と固定の掃引の計画を表示する。

```bash
verigate catalog packs/api_v2 --baseline
```

次のブロックは、欠陥のあるビルドで固定の掃引を実行し、欠陥の主張を1つ確かめる。これも手順5の続きである。エージェントも同じ`ProbeSession`を通し、同じ`max_plans`で動かす。

```python
from verigate.probes import ProbeSession, baseline_plans, probe_catalog, verify_claims

catalog = probe_catalog(pack)
session = ProbeSession(pack, oracle, lambda c: api_upgrade.execute_case(c, "v2-0.9"), catalog, max_plans=10)
for plan in baseline_plans(catalog):
    session.run_plan(plan, "fixed sweep")
failed = [r["case_id"] for r in session.results if r["qualification"] == "Failed"]
print(len(failed), "of", len(session.results), "probes failed;", session.untested())
claims = verify_claims([{"rule_id": "API-MAP-BAL-01", "evidence_case_ids": failed}], session.results)
print([c["status"] for c in claims])
```

例では、最後の行に`['Verified']`と表示される。`verify_claims`が主張を`Verified`とするのは、主張が引用したケースのどれかが、主張の挙げた規則で実際に不合格になった場合だけである。そうでなければ、主張は`Unverified`のまま残る。

**合格基準：** 同じ計画の予算で、エージェントの検証済みの所見が、固定の掃引と導出スイートが見つけるものを上回る。または、別の形で価値を示してある（たとえば、より良い入力モデルや説明）。導出に勝てないエージェントを、欠陥を見つけるものとして示してはならない。

**記録：** 予算、3つすべての結果、`Unverified`の主張。

## 10. 人の判断のために証拠を引き渡す

ここまでの手順で証拠がそろう。それをもとに決めるのは人である。参加者ごとに次を記録する。

- `pack_id`、`version`、パックのSHA-256
- 設定と、ツールキットの版
- スイートの要約
- 仕分けの表
- 仕様の問いへの答え

準備状況が`Ready`になるのは、必要な証拠がすべてそろっていて、新しく、改ざんされておらず、合格している場合だけである。欠けているものがあれば`Unknown`になる。

そのうえで、人が、その証拠を固定したスナップショットを承認する。エージェントは承認できない。スナップショットの作成者も承認できない。判断の側の流れを最初から最後まで見るには、`verigate demo`を実行する。受発注のパックを使う。

## 合格基準のまとめ

| 手順 | 合格基準 | 記録 |
| --- | --- | --- |
| 1 検証 | パックが妥当 | パックのID、版、SHA-256 |
| 2 参照ビルド | 導出ケースが合格するか、各不合格が分類済みの問い | 問いと答え |
| 3 候補ビルド | 両方のスイートに合格 | 欠陥の署名 |
| 4 参加者 | それぞれ自分の設定で判定 | 設定 |
| 5 変異 | すべての生存変異を仕分け済み | 検出率、仕分けの表 |
| 6 リーフ | 正当な理由のない、拘束されていないリーフがない | 理由 |
| 7 一致 | ダイジェストが不変か、すべての変化を説明済み | 固定したダイジェスト |
| 8 汎用性 | コアの変更がなく、パックはデータだけ | 所見 |
| 9 AI | 同じ予算で両方の基準線を超える検証済みの価値 | 予算と結果 |
| 10 判断 | 証拠がそろっていて新しい | スナップショットと承認 |
