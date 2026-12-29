# verigateの設定：パック、参加者ごとの設定、CLI

[English](./configuration.md) | 日本語

このガイドは、パックを書く人、保守する人、コマンドラインからverigateを動かす人のための参照資料である。キー、検査の種類、関数、コマンドがそれぞれ何をするのか、誤るとどうなるのかを調べるときに使う。最初から最後まで読む必要はない。

| 調べたいこと | 見るところ |
| --- | --- |
| パックにどのファイルがあり、`pack.json`の各キーが何を意味するか | 1節と2節 |
| 検査と式の書き方 | 3節と4節 |
| 試験ケースを導けるように入力を記述する方法 | 5節 |
| 異なる値で動く参加者を判定する方法 | 6節 |
| CLIが読み書きする記録の形式 | 7節 |
| コマンドと終了コード | 8節 |

初めてパックを書くなら、[作成ガイド](./authoring.ja.md)から始める。仕様からパックを1つ作る。書き上げたパックで新しいドメインを手順どおりに確かめるには、[検証ガイド](./verification.ja.md)に従う。

例には、同梱の合成の顧客APIパック[packs/api_v2](../packs/api_v2/pack.json)を使う。コマンドはツールキットのルートディレクトリで実行する。

## 1. パックのファイル

パックはディレクトリで、必須なのは`pack.json`だけである。パックにはデータだけを置き、コードは置かない。パックの中にそれ以外の種類のファイルがあれば、ツールキットの試験が拒否する。

| ファイル | 必須 | 目的 |
| --- | --- | --- |
| `pack.json` | はい | 規則、層、観測のキー、出力の形式とスキーマ、参照モデル、検査、リプレイの期待、入力モデル |
| `schemas/…` | 出力にスキーマがある場合 | 固定したJSON SchemaやXSD。SHA-256は`pack.json`にある。ファイルが欠けていたり改変されていたりすれば、スキーマの層は`Incomplete`になる |
| `cases.jsonl` | いいえ | 手書きのケース。1行に1つのJSONオブジェクト（7節） |
| `golden/expectations.json` | いいえ | 参照モデルに優先する、手書きの期待結果（7節） |

## 2. `pack.json`のキー

ローダーは、読み込むときにファイル全体を検証する。未知のキー、宣言されていない層、宣言されていない規則を引用する検査は、設定の誤りである。verigateは判定を始める前にこれを報告するので、判定の結果として現れることはない。最上位にある`x-`で始まるキーは無視されるので、パックに注記を付けられる。

| キー | 必須 | 意味 |
| --- | --- | --- |
| `schema` | いいえ | ある場合は`verigate.pack/v1`でなければならない |
| `pack_id`、`version` | はい | 規則の識別子。どの証拠にも、この2つをパックのSHA-256（`verigate validate`が表示する）とともに記録する |
| `profile_id`、`status`、`description` | いいえ | レビュー担当者向けの自由記述 |
| `settings` | いいえ | 式が`{"param": …}`で読む既定のパラメータ。たとえばコード表である。参加者ごとに上書きできる（6節） |
| `rules` | はい | `{rule_id, layer, text, severity?}`の一覧。`text`はレビュー済みの文で、すべての所見がこれを引用する |
| `layers` | はい | 順序付きの層の名前。名前は自由に決める（下記） |
| `observation` | いいえ | 観測の中のキーの名前。`outcomes`（既定は`outcomes`）、`accepted`（`accepted`）、`reason`（`reject_reason`）、`output`（`output`） |
| `output` | はい | `format`（`xml`か`json`）、`aliases`（パスの接頭辞の短い名前）、XMLなら`namespace`、そして`schema` |
| `output.schema` | いいえ | 固定したスキーマ。`{layer, rule_id, path, sha256, url?, ref?}`（下記） |
| `expectation` | はい | 結果（受理か拒否か）の参照モデル。`{layer, rule_id, reject_when, idempotency?}`（下記） |
| `derive` | いいえ | 出力の値の参照モデル。入力から期待する値をそれぞれ計算する、名前付きの式である。検査は`{"ref": name}`で読む |
| `stages` | いいえ | 順序付きの検査のまとまり。`{name, derive?, checks}`（下記） |
| `replay` | いいえ | 再送と非同期の状態に対する期待（下記）。リプレイのないドメインでは省く |
| `inputs` | いいえ | 境界ケースとプローブ目録を導くための入力モデル（5節） |

このガイドでは、キーの後ろの`?`は任意であることを示す。「下記」としたキーを、以下で説明する。

**`layers`。** 層は、判定の中で関連する所見をまとめる。名前は自由に決めてよい。決済のパックは`L1`〜`L5`と`EXP`を、顧客APIのパックは`SCHEMA`、`USAGE`、`MAPPING`、`LOSS`、`OUTCOME`を使う。

**`output.schema`。** `path`はパックからの相対パスで、パックの外は指せない。`sha256`はファイルの内容を正確に固定する。スキーマを再配布できない場合は、`url`（httpsのみ）を加える。`verigate fetch-schema`がスキーマをダウンロードし、ダイジェストを確かめる。

**`expectation`。** `reject_when`は`{code, when}`の順序付きの一覧である。最初に真になった`when`が、期待する拒否コードを決める。どれも真にならなければ、入力は受理されると期待する。

システムがキーで再送を見分けなければならない場合は、`idempotency: {key, conflict_code}`を加える。期待する結果は内容によって変わる。

- 同じキーで同じ内容の再送は、再び受理される。新しいものを作ってはならない。
- 同じキーで内容が違う再送は、`conflict_code`で拒否される。

**`stages`。** 段階は順に実行される。`derive: true`なら、その段階の検査の前に参照モデルを計算する。段階の中でエラーが起きると残りの段階は実行されず、影響を受けた層は`Error`になる。

**`replay`。** リプレイの層は、`kind: "replay"`のケースと、2つ以上の手順を持つケースについて判定する。支払いや受注のIDなどのキーごとに、システムの記録を期待と比べる。

| `replay`のキー | 意味 |
| --- | --- |
| `layer` | 所見を入れる層 |
| `ledger`、`statuses` | 観測の中の2つのキーの名前。前者はキーから`{"count": n}`への対応、後者はキーから最後の状態への対応を持つ |
| `max_settlements` | 1つのキーを決済してよい回数（既定は1） |
| `final_status` | 受理したすべてのキーが到達しなければならない状態 |
| `intermediate` | キーがその状態で止まったときに引用する規則を、状態ごとに示す対応表 |
| `settled_twice_rule`、`uncorrelated_rule`、`final_status_rule` | 決済の回数が多すぎるとき、状態がないとき、最終の状態でも`intermediate`にある状態でもないところで止まったときに、それぞれ引用する規則 |
| `key_display_len` | 所見に出すキーの文字数（既定は8） |
| `scenarios` | `response_pattern`のプローブとしてエージェントに示す名前 |

**パス。** JSONのパスはドット区切りで、`[]`は配列のすべての要素を選ぶ。たとえば`tags[]`、`lines[].amount`である。XMLのパスは`/`を使い、別名で始めてよい。たとえば`tx:RmtInf/Ustrd`である。`out`はパスにある最初の値を、`out_all`はすべての値を使う。

## 3. 検査の種類

検査は、生成された出力をパックの期待と比べ、違いがあれば所見を報告する。どの検査にも`type`、`rule_id`、`layer`が要る。`when`に式を書くと、その式が偽のとき検査を飛ばす。ここに挙げていないキーは拒否される。

| 種類 | 必須のキー | 任意のキー | 不合格になる条件 |
| --- | --- | --- | --- |
| `present` | `fields`（ラベル → 式） | | 式が空か欠けている（ラベルごとに所見を1つ） |
| `all_equal` | `pairs`（`[a, b]`の一覧）、`field`、`kind` | | いずれかの組が異なる |
| `equals` | `expected`、`actual`、`field` | `kind`、`render`（`short`は所見の値を80文字で切る。`raw`は切らない） | 値が異なる |
| `decimal_places` | `value`、`places`、`field` | `kind` | 小数の桁数が`places`でない（値がなければ飛ばす） |
| `no_control_chars` | | `kind` | 出力のいずれかのテキストのリーフ（末端の値）に制御文字がある |
| `max_count` | `values`、`max`、`field` | `kind`、`report`（偽なら所見に件数を出さない） | 値が`max`件を超える |
| `decimal_equals` | `amount`、`currency`、`expected_amount`、`expected_currency`、`field` | `kind` | 金額が同じ10進数でないか、通貨が異なる |
| `preserved` | `expected`、`actual`、`field` | `stuffing`（`{rule_id, min_len, exclude}`） | テキストが切り詰められたか改変された（一覧なら、どれかの要素が異なる） |

システムが、あふれた分を無関係な項目に押し込むおそれがあるなら、`preserved`に`stuffing`を加える。欠けた部分を他のテキスト項目からも探し、見つかれば`stuffed`として報告する。

すべての検査の結果は、ケースごとに1つの判定にまとまる。まとめ方は固定で、どのパックでも同じである。

1. `Fail`の層が1つでもあれば、ケースは`Failed`になる。
2. そうでなく、`Error`か`Incomplete`の層があれば`Incomplete`になり、決して`Passed`にはならない。主な原因は、スキーマの欠落、観測の欠落、オラクル（合否を決める判定器）の例外である。
3. どちらでもなければ`Passed`になる。

## 4. 式言語

式は、パックの中で値を計算する。期待する値、拒否の条件、検査に渡す値に使う。式は、JSONのスカラー、式の一覧、あるいはちょうど1つの演算子を持つオブジェクトである。

この言語は、わざと小さくしてある。レビュー担当者がパックを読めるようにし、パックからコードが動かないようにするためである。パックは関数を定義することも、何かをimportすることもできない。入れ子は32段、正規表現は256文字までに制限される。未知の演算子や関数は、パックの読込み時に拒否される。インストールした版で使えるものは`verigate functions`で表示する。

演算子を1つ持つオブジェクトは、次の値になる。

| 演算子 | 値 |
| --- | --- |
| `const` | リテラル（リテラルの一覧やオブジェクトに使う） |
| `input` | ケースの入力の、ドット区切りのパスにある値。値がなければ`default`を使う。`default`もなければ、欠けたパスはオラクルの`Error`になる |
| `param` | 設定（6節） |
| `item` | `map`の中の現在の要素の項目（`""`は要素そのもの）。`input`と同じく`default`を取る |
| `ref` | `derive: true`の段階での、参照モデル（`derive`）の値 |
| `out`、`out_all` | 生成された文書のパスにある、最初の値またはすべての値 |
| `out_attr` | `[path, name]`：パスにある最初の要素の属性（XML） |
| `concat` | 一覧の連結 |
| `map` | `{over, do}`：`over`の各要素について`do`を評価する |
| `fn` | `{fn, args}`：下の関数のいずれかの呼出し |

`fn`は引数を先に評価する。そのため`if`では、両方の分岐が常に評価される。使わない側の分岐で起きたエラーも、エラーになる。

`fn`で呼び出せる関数は次のとおりである。引数の順序や意味がわかりにくいものは、括弧の中に示す。

| 分類 | 関数 |
| --- | --- |
| テキスト | `nfkc`（UnicodeのNFKCの後に前後の空白を除く）、`lower`、`upper`、`strip`、`len`、`str`、`int`、`join`（要素、区切り）、`slice`（値、開始、終了?）、`chunks`（テキスト、大きさ）、`startswith`、`matches`（テキスト、正規表現）、`digits`（数字だけか）、`has_control`（テキストか一覧） |
| 日付 | `valid_date_yyyymmdd`、`iso_date_from_yyyymmdd` |
| 数値（正確な10進数。浮動小数点は使わない） | `decimal`（またはなし）、`decimal_minor`（補助単位、小数桁）、`format_minor`（補助単位、小数桁 → テキスト）、`add`、`sub`、`mul`、`sum`、`max`、`min` |
| 論理と比較 | `eq`、`ne`、`lt`、`le`、`gt`、`ge`、`not`、`or`、`any`、`all`、`in`、`not_in`、`if`（条件、真のとき、偽のとき）、`coalesce`、`is_none`、`is_int` |
| 表と集まり | `lookup`（キー、表、既定値?）、`get`（表、キー、既定値）、`unique`、`range` |

次の2つの関数には注意が要る。

- `matches`は先頭だけに固定される。末尾も固定するには、正規表現に`\Z`を使う。
- `lookup`は、既定値がなければ未知のキーをオラクルの`Error`にする。決して合格にはならない。

これらの関数で表せない論理が規則に必要なら、コアに関数を加える。その変更は試験を付けてレビューする。パックにコードを置いてはならない。この手間は意図したものである。

## 5. 入力モデル

入力モデルは、妥当な入力とは何かを記述する。verigateはここから、境界ケースと、エージェントが要求できるプローブ（試験の要求）を導く。そのため、ケースを1件ずつ手で考えなくてよい。

`inputs`には次のキーがある。

- `base`：妥当な入力1件
- `fields`：パスから項目の定義への対応。`tags[]`や`lines[].qty`のようなパスは、一覧の最初の要素を指す
- `resend_change`（任意）：バリアント`changed`の`resend`プローブが変える項目

各項目には、それが確かめる`rules`を挙げてよい。導出したケースとプローブがそれを引用する。生成される境界値は、項目の型で決まる。

| 型 | 必須 | 任意 | 導出する境界値 |
| --- | --- | --- | --- |
| `text` | `max_len` | `min_len`（既定は0）、`charsets`（`ascii`、`halfwidth-kana`、`fullwidth-kana`、`latin-accented`。既定は`ascii`） | 文字種ごとに長さ min、max(min, 1)、max、max+1。`min_len`が0より大きければ空白。制御文字 |
| `int` | `min`、`max` | | min、min−1、max、max+1、0 |
| `digits` | `len` | | すべて0、先頭が0、すべて9、1桁短い、1桁長い、数字以外を含む |
| `pattern` | `valid`、`invalid` | | 挙げた各値 |
| `enum` | `values` | `invalid` | 各値と各不正値 |
| `date` | `valid`、`invalid` | | 挙げた各値 |
| `list` | `max_items` | `min_items` | 件数 min、min−1、1、max、max+1。基本の要素の複製で作る |

`verigate derive`は、項目と境界値の組ごとに1件と、変更しない基本の入力1件のケースを作る。期待値は参照モデルから得るので、手で書くものはない。

`verigate catalog`は、エージェントが要求できる型付きのプローブを導く。12件を超えるプローブの計画は、丸ごと拒否される。

## 6. 参加者ごとの設定

参加者（銀行、販売者、テナント）は、同じインターフェースを異なるパラメータで動かすことがある。コード表、通貨の一覧、氏名の順序などである。パックの`settings`は既定値なので、参加者の出力を判定するときは、その参加者の値を渡す。

- CLI：`verigate judge … --settings '{"name_order": "family_given"}'`（`verigate leaves`も受け付ける）
- Python：`Oracle(pack, golden, settings={"name_order": "family_given"})`

**設定は期待値の一部である。** 設定を誤ると、正しいシステムが壊れているように見える。顧客APIの例では、あるテナントが姓を先に表示する。ビルドは正しいのに、既定の設定で判定すると、手書きの12件のうち8件が不合格になる。

**上書きは浅い。** 渡した最上位のキーごとに、パックの値を丸ごと置き換える。表の1項目だけを変えたいときも、表全体を渡す。

どの証拠にも、判定に使った設定を`pack_id`、`version`、パックのSHA-256と並べて保存する。設定の変更は、規則の変更と同じようにレビューする。

## 7. ケース、観測、goldenの期待値

verigateとやり取りするファイルである。ケースは何を送るかを、観測はシステムが何をしたかを記録する。goldenの期待値には、任意で、期待する結果を手で書く。ケースと観測のファイルはJSON Lines、つまり1行に1つのオブジェクトである。goldenのファイルは、全体で1つのJSONオブジェクトである。

| 記録 | 形 |
| --- | --- |
| ケース | `case_id`（または`template_id`）。`input`、または複数の手順を持つケースなら`inputs`と`steps: [{"send": name}, …]`。`kind`（`convert`か`replay`）。任意で`intent`、`rule_ids`、`scenario` |
| 観測 | `{"case_id": …, "observation": {…}}`（下記） |
| golden | `{template_id: {"steps": [{"accepted": true}, {"accepted": false, "reject_reason": "E-ID"}]}}` |

`observation`の中では、パックが宣言したキーの名前を使う（2節）。パックの`outcomes`のキーの下に、手順ごとに1つのオブジェクトを置き、パックの`accepted`、`reason`、`output`のキーを書く。リプレイなら、パックの`ledger`と`statuses`のキーも加える。観測のないケースは`Incomplete`として数える。

顧客APIのパックは、これらのキーを`responses`、`ok`、`error`、`body`に変えている。そのため、観測は次のようになる。

```json
{"case_id": "A001", "observation": {"responses": [{"ok": true, "error": null, "body": "{\"id\": \"CUS0001234\", …}"}]}}
```

観測は、自分の試験の実行役が被試験システムから作る。同梱の例では`verigate simulate`がその役を担う。

## 8. コマンドライン

| コマンド | 目的 |
| --- | --- |
| `verigate validate PACK` | パックを読み込んで検証し、ID、版、SHA-256、層を表示する |
| `verigate derive PACK [--out FILE]` | 導出した境界スイートを書き出す |
| `verigate catalog PACK [--baseline]` | プローブ目録を表示する。`--baseline`なら、AIを使わない固定の掃引（決まったプローブを順に試す計画）も表示する |
| `verigate judge PACK --cases FILE --observations FILE [--golden FILE] [--settings JSON] [--out FILE]` | 記録した観測を判定し、要約を表示して判定を書き出す |
| `verigate leaves PACK --cases FILE --observations FILE --case-id ID [--golden FILE] [--settings JSON]` | 受理された出力1件について、どの規則にも拘束されていない値を調べる（出力リーフの感度） |
| `verigate functions` | 式の演算子と関数の一覧を表示する |
| `verigate fetch-schema PACK` | 固定したスキーマを`url`からダウンロードし、ダイジェストを確かめる |
| `verigate simulate {orders,api} --build B --cases FILE --out FILE [--settings JSON]` | 同梱の例のシステムを動かして観測を記録する |
| `verigate demo [--domain {orders,api}] [--packs DIR] [--mutation]` | 同梱のパックで、最初から最後までの流れをデモする |
| `verigate evaluate (--out DIR \| --check DIR) [--only ID] [--packs DIR]` | ツールキット自身の証拠を再生成する。`--check`では、証拠が古ければ失敗する |

スクリプトやCIのジョブは、終了コードで結果を知る。

| 終了コード | 意味 |
| --- | --- |
| `0` | 成功 |
| `1` | 不正なパック、合格しなかった判定ケース、または古い証拠 |
| `2` | 使い方の誤り。ソースのチェックアウトの外で同梱のパックが見つからない場合も含む。その場合は`--packs`を渡す |

次のコマンドは、典型的な流れを示す。パックを検証し、ケースを導き、観測を記録して判定する。最後のコマンドは、わざと誤った設定を使い、終了コード1で終わる。ツールキットの試験は、`$OUT`を一時ディレクトリにして、これらを書かれたとおりに実行する。

```bash
verigate validate packs/api_v2
verigate functions
verigate derive packs/api_v2 --out "$OUT/derived.jsonl"
verigate simulate api --build v2-1.0 --settings '{"name_order": "family_given"}' --cases packs/api_v2/cases.jsonl --out "$OUT/tenant-jp.jsonl"
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl" --settings '{"name_order": "family_given"}'
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl"  # exit 1: 参加者の設定を誤って判定した
```
