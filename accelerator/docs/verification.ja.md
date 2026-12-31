# verigateで新しいドメインを検証する

[English](./verification.md) | 日本語

パックを書き終え、その結果を信頼してよいかを判断する人に向けて、検証の手順をまとめています。手順を終えると、次の3つの問いに答えられます。

- エンジンを変更せずに、ツールキットで自分のドメインを判定できるか。
- オラクル（合否を判定するパックとエンジン）とテストスイートは、実際の欠陥を見つけるのに十分か。
- 仕様から導出した試験ケースで見つかるもの以外に、AIエージェントが見つけるものはあるか。

手順は番号順に進めてください。各手順には、目的、実行するコマンド、期待される表示を記載し、最後に合格基準と残すべき記録を示します。末尾の[合格基準のまとめ](#合格基準のまとめ)はチェックリストとして使えます。

例として、同梱している合成データの顧客APIパック[packs/api_v2](../packs/api_v2/pack.json)と、そのサンプルシステムを使います。システムには、正しいビルド`v2-1.0`と、欠陥を3つ仕込んだビルド`v2-0.9`があります。実際に検証するときは、パックを自分のものに、サンプルシステムを自分の試験実行環境に置き換えてください。キーとコマンドの説明は[設定ガイド](./configuration.ja.md)にあります。

コマンドはすべてツールキットのルートディレクトリで実行し、`$OUT`には一時ディレクトリを設定します。このガイドにある`verigate`コマンドとPythonのコードは、ツールキット自身のテストでも同じ条件ですべて実行しています。

## 0. 前提

- **ツールキット：** Python 3.13が必要です。ツールキットのルートディレクトリで`pip install -e ".[test]"`を実行し、インストールしておきます（同等の`uv pip install`でもかまいません）。
- **合意済みの規則：** IDを付けた文の形で書き、あらかじめ決めた特定の**規則の責任者**と合意しておきます。手順2では仕様についての問いが出てきますが、答えられるのは規則の責任者だけです。責任者がいない場合は、検証を始めないでください。
- **規則を記述したパック：** まだなければ、先に[作成ガイド](./authoring.ja.md)に沿って書きます。
- **システムの2つのビルド：** 正しいと考えている**参照ビルド**と、検証したい**候補ビルド**を用意します。どちらも自分の環境で動かします。verigateが行うのは、出力された結果の判定だけです。

## 1. パックを検証する

最初に、verigateがパックを読み込めることを確かめます。

```bash
verigate validate packs/api_v2
```

`"valid": true`と表示されれば成功です。この時点でローダーは、すべての検査が宣言済みの規則を引用していることと、パックに未知のキーがないことを確認済みです。

**合格基準：** パックが妥当である。

**記録：** 出力された`pack_id`、`version`、`sha256`。この3つがあれば、以後のどの結果についても、判定に使った規則を特定できます。

## 2. 境界スイートを導出し、参照ビルドで実行する

候補ビルドを試す前に、パックと仕様のほうを確かめます。verigateが各入力項目の境界でケースを導出するので、正しいと考えているビルドがすべてに合格するかを調べます。

```bash
verigate derive packs/api_v2 --out "$OUT/derived.jsonl"
verigate simulate api --build v2-1.0 --cases "$OUT/derived.jsonl" --out "$OUT/reference-derived.jsonl"
verigate judge packs/api_v2 --cases "$OUT/derived.jsonl" --observations "$OUT/reference-derived.jsonl" --out "$OUT/reference-verdicts.jsonl"
```

この例では導出した52件がすべて合格するため、要約には`Passed`だけが表示されます。

自分のドメインでは、合格しないケースが出ることもあります。原因は、参照ビルドの欠陥か、その境界での動作を仕様が定めていないという「仕様上の問い」のどちらかです。合格しなかったケースは、すべて規則の責任者に相談してください。決済レールの事例研究では、導出したケースのうち6件が合格せず、いずれも仕様上の問いになりました。スイートを合格させるために、導出したケースを削除してはいけません。

**合格基準：** 導出したすべてのケースが参照ビルドで合格する。*または*、合格しなかったすべてのケースを規則の責任者に相談し、欠陥か仕様上の問いかに分類してある。

**記録：** 仕様上の問いと、規則の責任者の回答。多くの場合、回答はパックの次のバージョンで新しい規則か新しい拒否コードになります。

## 3. 候補ビルドで、手書きのスイートと導出スイートを比べる

次に、検証したいビルドを、手書きのケースと導出したケースで1回ずつ判定します。両者を比べると、手書きのケースでは見えない問題も分かります。

```bash
verigate simulate api --build v2-0.9 --cases packs/api_v2/cases.jsonl --out "$OUT/candidate-hand.jsonl"
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/candidate-hand.jsonl"
verigate simulate api --build v2-0.9 --cases "$OUT/derived.jsonl" --out "$OUT/candidate-derived.jsonl"
verigate judge packs/api_v2 --cases "$OUT/derived.jsonl" --observations "$OUT/candidate-derived.jsonl"  # exit 1: 仕込んだ欠陥を検出
```

この例では、ビルドに欠陥があるにもかかわらず、手書きの12件はすべて合格します。一方、導出スイートでは3つの規則で7件が不合格になります。最後のコマンドが終了コード1で終わるのはそのためです。

**合格基準：** 候補ビルドが両方のスイートに合格する。それまでは、手書きのスイートの結果にかかわらず、準備完了とはみなしません。

**記録：** 不合格になった規則のIDと項目。この組み合わせを*欠陥シグネチャ*と呼びます。シグネチャは決定論的で、ケースを誰が、または何が選んだかに左右されないため、実行をまたいで比較できます。

## 4. 参加者ごとに、その参加者の設定で判定する

試験の期待値が間違っていると、正しいビルドでも不合格になります。この手順では、そのときの結果を実際に見ておきます。特徴を知っていれば、製品の欠陥として報告してしまう前に気づけます。

例に使うのは、姓を先に表示するテナントです。最初のコマンドで、正しいビルドがこのテナントに返す応答を記録します。残りの2つのコマンドでは**同じ観測ファイル**を2回判定し、1回目はテナントの設定、2回目はパックの既定の設定を使います。

```bash
verigate simulate api --build v2-1.0 --settings '{"name_order": "family_given"}' --cases packs/api_v2/cases.jsonl --out "$OUT/tenant-jp.jsonl"
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl" --settings '{"name_order": "family_given"}'
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl"  # exit 1: このテナントの設定ではない
```

ケース`A001`を見ると、応答には`Sato Hana`が入っており、このテナントではこれが正解です。1回目の判定はこの順序を期待しますが、2回目は既定の設定を使うため、`Hana Sato`を期待します。

| 判定 | 設定 | 結果 | 終了コード |
| --- | --- | --- | --- |
| 1回目 | テナント自身の設定 | 12件合格 | **0** |
| 2回目 | パックの既定の設定 | 8件不合格、4件合格 | **1** |

2回の判定で変わったのは期待値だけで、システムの出力は変わっていません。2回目は不合格になることを想定した対照試験です。自分のドメインで似た結果が出たら、製品の欠陥として起票する前に、試験の設定を調べてください。

**合格基準：** 各参加者の証拠を、記録済みのその参加者の設定で判定してある。

**記録：** 判定に使った設定。パックのバージョンと並べて残します。

## 5. 人が選んでいない変異で、オラクルとスイートを測る

仕込む欠陥を選ぶのは人なので、テストが何を探すかをすでに知っている場合があります。ソース変異を使えば、この偏りを避けられます。正しいコードにツールで小さな変更を1つずつ加え、オラクルがそのうちいくつを検出するかを数える方法です。変更を加えた写しを*変異*、どのケースでも検出されなかった変異を*生存変異*と呼びます。

準備として、importできるPythonの正しい参照実装が必要です。各変異では演算子か定数を1か所だけ変更し、対象はスイートで実行される行に限ります。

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

この例では、検出率0.878と生存変異6件が表示されます。検出率とは、異常終了したものを除いた変異のうち、オラクルが検出した割合です。生存変異は1件ずつ内容を読み、次の4つのいずれかに分類します。

| 分類 | 対応 |
| --- | --- |
| 到達可能な入力の範囲では等価 | なし |
| 試していない境界 | 入力モデルに項目や上限を加え、導出し直す |
| 仕様にない動作 | 仕様上の問いとして規則の責任者に確認する |
| 観測していない出力、または観測の取り決めの問題 | 規則で制約すべきかを決める |

検出率が1に届かないこと自体は、不合格の理由になりません。この例の生存変異6件のうち5件は等価で、到達可能などの入力に対しても元のコードと同じ動作をします。不合格とするのは、理由を説明できない生存変異が残った場合です。

手書きのスイートだけでも実行してください。この例では検出率は0.500で、導出スイートを加えると0.878に上がります。自分のドメインで導出スイートを加えても検出率が上がらない場合は、入力モデルの記述がおそらく不足しています。

**合格基準：** すべての生存変異を読んで分類し、分類に応じた対応を済ませてある。

**記録：** 検出率と、生存変異の分類表。

## 6. どの規則でも検査していない項目を洗い出す

どの規則にも制約されていない項目は、値が誤っていても不合格になるケースがありません。次のコマンドは、受理された出力1件のリーフ（末端の値）を1つずつ変更し、変更しても合格してしまうリーフを一覧にします。観測ファイルには、手順4で作ったものを使います。

```bash
verigate leaves packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl" --case-id A005 --settings '{"name_order": "family_given"}'
```

この例では10個のリーフがすべて制約されているため、`unconstrained`の一覧は空です。

**合格基準：** 一覧が空である。または、残った各項目に正当な理由がある（生成された日時など）。

**記録：** 正当と判断した理由。

## 7. オラクルを変える前に、現在の判定を固定する

既存のオラクルを置き換えるとき、パックを編集するとき、ツールキットを更新するときに行う手順です。オラクルを変更すると、意図していなかった判定まで変わることがあります。これを検知できるように、幅広いケースに対する現在の判定を固定しておき、変更後のオラクルが同じ判定を再現することを確かめます。

次のコードは手順5の続きで、すべての判定を1つのダイジェストにまとめます。ダイジェストを保存し、比較をテストに組み込んでください。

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

ダイジェストが一致すれば何も表示されず、異なる場合はアサーションで停止します。

**合格基準：** ダイジェストが一致する。または、変わった判定のすべてが意図した規則の変更で説明でき、その変更に対する新しい証拠がある。テストを合格させるためだけに、固定したダイジェストを更新してはいけません。

**記録：** 固定したダイジェスト。

事例研究では、手書きのオラクルの判定7,481件を宣言的エンジンがすべて再現することを確かめてから、置き換えを行いました。

## 8. エンジンを変更せずにドメインを追加できたことを確かめる

このツールキットは、エンジンが特定のドメインに依存しないと主張しています。コアの変更が必要なパックが1つでもあれば、この主張は成り立ちません。そのため、新しいドメインを追加するたびに次の点を確かめます。

1. パックのディレクトリにあるのは、`pack.json`、スキーマ、JSON Linesのケース、goldenのファイルといったデータだけである。
2. 判定のコアに当たる、`src/verigate/`の下の`spec.py`、`expr.py`、`engine.py`、`adapters/`、`probes.py`を1つも変更していない。着手時のリリースに対して`git diff --stat`を実行し、出力が空であることを確かめる。
3. それ以外に変更が必要だったもの（サンプルシステム、補助関数、新しい関数）を、理由とともに所見として記録してある。

**合格基準：** 1と2が成り立つ。成り立たない場合は、ほかのコアの変更と同じように、テストを付けてレビューを受ける。

**記録：** 3の所見。

顧客APIのパックは1と2を満たしました。ただし、出力リーフを調べる補助関数に、観測のキーが1つハードコードされていることが見つかり、[ホワイトペーパー](./white-paper.ja.md#付録c-ツールキットの仕組み)に記録しています。

ここまで終えたら、エンジンの作者以外の人に、別のドメインで手順1〜8を繰り返してもらいます。移植性はそこで初めて本当に試されますが、このツールキットはまだその試験に合格していません。

## 9. 同じ予算で、AIエージェントを基準となる方法と比べる

試験の一部をAIエージェントに選ばせる場合の手順です。より単純な方法では見逃すものを、エージェントが見つけるかどうかを確かめます。比較の基準には、AIを使わない次の2つを使います。

- **固定スイープ**：決まったプローブ（試験の要求）の一覧を、毎回そのまま実行する
- **導出スイート**：手順2で作ったもの

エージェントには、要求できるプローブの一覧であるプローブ目録を渡します。オラクルとgoldenのファイルは決して渡さないでください。目録と、固定スイープで使う計画は、次のコマンドで表示できます。

```bash
verigate catalog packs/api_v2 --baseline
```

次のコードも手順5の続きです。欠陥のあるビルドで固定スイープを実行し、欠陥の主張を1つ検証します。エージェントも同じ`ProbeSession`を通し、`max_plans`をそろえて動かしてください。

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

この例では、最後の行に`['Verified']`と表示されます。`verify_claims`が主張を`Verified`とするのは、主張に引用されたケースのいずれかが、主張で挙げた規則に実際に違反して不合格になった場合だけです。それ以外の主張は`Unverified`のまま残ります。

**合格基準：** 計画の数を同じにしたとき、エージェントによる検証済みの所見が、固定スイープと導出スイートで見つかるものを上回る。または、より良い入力モデルや説明など、別の形で価値が示されている。導出に勝てないエージェントを、欠陥を見つけるものとして紹介してはいけません。

**記録：** 予算、3つの方法それぞれの結果、`Unverified`になった主張。

## 10. 人が判断できるように証拠を引き渡す

ここまでの手順で得られるのは証拠であり、それをどう扱うかは人が決めます。参加者ごとに次の内容を記録してください。

- `pack_id`、`version`、パックのSHA-256
- 設定と、ツールキットのバージョン
- スイートごとの要約
- 生存変異の分類表
- 仕様上の問いへの回答

準備状況が`Ready`になるのは、必要な証拠がすべてそろっていて、新しく、改ざんされておらず、合格している場合だけです。欠けているものがあれば`Unknown`になります。

その後、証拠を固定したスナップショットを人が承認します。エージェントとスナップショットの作成者は承認できません。この判断の流れは、受発注のパックを使う`verigate demo`を実行すると、最初から最後まで確認できます。

## 合格基準のまとめ

| 手順 | 合格基準 | 記録 |
| --- | --- | --- |
| 1 検証 | パックが妥当 | パックのID、バージョン、SHA-256 |
| 2 参照ビルド | 導出したケースが合格、または不合格がすべて分類済みの問い | 問いと回答 |
| 3 候補ビルド | 両方のスイートに合格 | 欠陥シグネチャ |
| 4 参加者 | それぞれ自分の設定で判定済み | 設定 |
| 5 変異 | すべての生存変異を分類済み | 検出率、分類表 |
| 6 リーフ | 制約のないリーフに、理由を説明できないものがない | 正当と判断した理由 |
| 7 一致 | ダイジェストが不変、またはすべての変化を説明済み | 固定したダイジェスト |
| 8 汎用性 | コアの変更がなく、パックはデータだけ | 所見 |
| 9 AI | 同じ予算で、両方の基準を超える価値を検証済み | 予算と結果 |
| 10 判断 | 証拠がそろっていて新しい | スナップショットと承認 |
