# verigateの設定：パック、参加者ごとの設定、CLI

[English](./configuration.md) | 日本語

パックを作成・保守する方と、コマンドラインからverigateを実行する方に向けて、キー、検査の種類、関数、コマンドの働きと、指定を誤ったときの動作をまとめたリファレンスです。必要な箇所だけを参照すればよく、通読する必要はありません。

| 調べたいこと | 参照先 |
| --- | --- |
| パックを構成するファイルと、`pack.json`の各キーの意味 | 1節と2節 |
| 検査と式の書き方 | 3節と4節 |
| 試験ケースを導出できるように入力を記述する方法 | 5節 |
| 異なる値で動く参加者を判定する方法 | 6節 |
| CLIが読み書きする記録の形式 | 7節 |
| コマンドと終了コード | 8節 |

初めてパックを書く場合は、仕様からパックを1つ作り上げる[作成ガイド](./authoring.ja.md)から始めてください。完成したパックを使って新しいドメインを手順に沿って検証する場合は、[検証ガイド](./verification.ja.md)に進みます。

例には、同梱している合成の顧客APIパック[packs/api_v2](../packs/api_v2/pack.json)を使います。コマンドは、ツールキットのルートディレクトリで実行してください。

## 1. パックを構成するファイル

パックの実体はディレクトリで、必須のファイルは`pack.json`だけです。パックに置けるのはデータだけで、コードは置けません。データ以外の種類のファイルが含まれていると、ツールキットのテストで拒否されます。

| ファイル | 必須 | 目的 |
| --- | --- | --- |
| `pack.json` | はい | 規則、層、観測のキー、出力の形式とスキーマ、参照モデル、検査、再送に関する期待、入力モデル |
| `schemas/…` | 出力にスキーマがある場合 | 固定したJSON SchemaまたはXSD。SHA-256は`pack.json`に記録する。ファイルが欠落または改変されていると、スキーマの層は`Incomplete`になる |
| `cases.jsonl` | いいえ | 手書きのケース。1行に1つのJSONオブジェクトを書く（7節） |
| `golden/expectations.json` | いいえ | 参照モデルより優先される、手書きの期待結果（7節） |

## 2. `pack.json`のキー

ローダーは、読み込み時にファイル全体を検証します。未知のキー、宣言していない層、宣言していない規則を指定した検査があれば、設定エラーになります。このエラーは判定を始める前に報告されるため、判定結果に紛れ込むことはありません。なお、最上位にある`x-`で始まるキーは無視されるので、パックに注記を付けるのに使えます。

| キー | 必須 | 意味 |
| --- | --- | --- |
| `schema` | いいえ | 指定する場合は`verigate.pack/v1`でなければならない |
| `pack_id`、`version` | はい | どの規則かを識別する情報。すべての証拠に、両方をパックのSHA-256（`verigate validate`で表示）とともに記録する |
| `profile_id`、`status`、`description` | いいえ | レビュー担当者向けの自由記述 |
| `settings` | いいえ | 式が`{"param": …}`で読む既定のパラメータ（コード表など）。参加者ごとに上書きできる（6節） |
| `rules` | はい | `{rule_id, layer, text, severity?}`の一覧。`text`はレビュー済みの文で、すべての所見に引用される |
| `layers` | はい | 層の名前を順に並べた一覧。名前は自由に決める（下記） |
| `observation` | いいえ | 観測で使うキーの名前。`outcomes`（既定は`outcomes`）、`accepted`（`accepted`）、`reason`（`reject_reason`）、`output`（`output`） |
| `output` | はい | `format`（`xml`または`json`）、`aliases`（パスの接頭辞に付ける短い名前）、XMLの場合の`namespace`、および`schema` |
| `output.schema` | いいえ | 固定したスキーマ。`{layer, rule_id, path, sha256, url?, ref?}`（下記） |
| `expectation` | はい | 結果（受理か拒否か）の参照モデル。`{layer, rule_id, reject_when, idempotency?}`（下記） |
| `derive` | いいえ | 出力値の参照モデル。期待する値を1つずつ入力から計算する、名前付きの式の集まり。検査からは`{"ref": name}`で読む |
| `stages` | いいえ | 検査を実行順にまとめたもの。`{name, derive?, checks}`（下記） |
| `replay` | いいえ | 再送と非同期の状態に関する期待（下記）。再送のないドメインでは省略する |
| `inputs` | いいえ | 境界ケースとプローブ目録の導出に使う入力モデル（5節） |

このガイドでは、省略できるキーの後ろに`?`を付けています。以下では、表に「下記」とあるキーを順に説明します。

`layers`に並べる層は、関連する所見を判定の中でまとめる単位です。名前は自由に決められます。たとえば決済パックは`L1`〜`L5`と`EXP`を、顧客APIのパックは`SCHEMA`、`USAGE`、`MAPPING`、`LOSS`、`OUTCOME`を使っています。

`output.schema`の`path`はパックからの相対パスで、パックの外は指定できません。`sha256`は、使用するファイルを内容まで厳密に固定するためのものです。再配布できないスキーマの場合は`url`（httpsのみ）を追加すると、`verigate fetch-schema`でダウンロードしてダイジェストを照合できます。

`expectation`の`reject_when`には、`{code, when}`を優先順に並べます。最初に真になった`when`に対応するコードが、期待する拒否コードです。どれも真にならなければ、その入力は受理されるものと期待します。

キーを使って再送を識別する必要があるシステムでは、`idempotency: {key, conflict_code}`も追加します。この場合、期待する結果は内容が同じかどうかで変わります。

- キーも内容も同じ再送は、もう一度受理される。ただし、新しいものを作ってはならない。
- キーが同じで内容が異なる再送は、`conflict_code`で拒否される。

`stages`に並べた段階は、上から順に実行されます。`derive: true`を指定した段階では、検査の前に参照モデルが計算されます。段階の途中でエラーが起きると残りの段階は実行されず、影響を受ける層は`Error`になります。

`replay`で定義する再送の層は、`kind: "replay"`のケースと、手順が2つ以上あるケースで判定されます。支払いや受注のIDなどのキーごとに、システムの記録と期待を比べます。

| `replay`のキー | 意味 |
| --- | --- |
| `layer` | 所見を入れる層 |
| `ledger`、`statuses` | 観測に含まれる2つのキーの名前。前者にはキーから`{"count": n}`への対応表、後者にはキーから最後の状態への対応表が入る |
| `max_settlements` | 1つのキーを決済してよい回数（既定は1） |
| `final_status` | 受理したすべてのキーが到達しなければならない状態 |
| `intermediate` | キーが途中の状態で止まったときに所見に示す規則を、状態ごとに定めた対応表 |
| `settled_twice_rule`、`uncorrelated_rule`、`final_status_rule` | 所見に示す規則。順に、決済回数が多すぎる場合、状態がない場合、最終状態でも`intermediate`に挙げた状態でもないところで止まった場合に使う |
| `key_display_len` | 所見に表示するキーの文字数（既定は8） |
| `scenarios` | `response_pattern`のプローブとしてエージェントに提示する名前 |

出力の値を指すパスは、JSONとXMLで書き方が異なります。JSONのパスは`tags[]`や`lines[].amount`のようにドットで区切り、`[]`で配列の全要素を選びます。XMLのパスは`tx:RmtInf/Ustrd`のように`/`で区切り、先頭に別名を使えます。パスに該当する値が複数ある場合、`out`は最初の値だけを、`out_all`はすべての値を使います。

## 3. 検査の種類

検査では、システムの出力をパックの期待と比べ、違いがあれば所見を報告します。`type`、`rule_id`、`layer`はすべての検査で必須です。必要に応じて`when`に式を書くこともでき、その式が偽なら検査は省略されます。ここに挙げていないキーは拒否されます。

| 種類 | 必須のキー | 任意のキー | 不合格になる条件 |
| --- | --- | --- | --- |
| `present` | `fields`（ラベル → 式） | | 式の値が空、または存在しない（ラベルごとに所見を1つ報告） |
| `all_equal` | `pairs`（`[a, b]`の一覧）、`field`、`kind` | | 値が異なる組が1つでもある |
| `equals` | `expected`、`actual`、`field` | `kind`、`render`（`short`は所見に出す値を80文字で切る。`raw`は切らない） | 値が異なる |
| `decimal_places` | `value`、`places`、`field` | `kind` | 小数の桁数が`places`と異なる（値がなければ検査を省略） |
| `no_control_chars` | | `kind` | 出力に含まれるテキストのリーフ（末端の値）のどれかに制御文字がある |
| `max_count` | `values`、`max`、`field` | `kind`、`report`（偽なら所見に件数を出さない） | 値が`max`件を超える |
| `decimal_equals` | `amount`、`currency`、`expected_amount`、`expected_currency`、`field` | `kind` | 金額が10進数として一致しない、または通貨が異なる |
| `preserved` | `expected`、`actual`、`field` | `stuffing`（`{rule_id, min_len, exclude}`） | テキストが切り詰められた、または改変された（一覧の場合は、異なる要素が1つでもある） |

入りきらなかった文字列を、システムが無関係な項目に押し込むおそれがある場合は、`preserved`に`stuffing`を追加します。欠けた部分をほかのテキスト項目からも探し、見つかれば`stuffed`として報告します。

すべての検査の結果は、ケースごとに1つの判定に集約されます。集約の規則は固定で、どのパックでも同じです。

1. `Fail`の層が1つでもあれば、ケースは`Failed`になります。
2. `Fail`の層がなく、`Error`か`Incomplete`の層があれば、ケースは`Incomplete`になります。`Passed`になることはありません。主な原因は、スキーマの欠落、観測の欠落、オラクル（合否を決める判定器）で起きた例外です。
3. どちらにも当てはまらなければ、ケースは`Passed`になります。

## 4. 式言語

式は、期待する値、拒否の条件、検査に渡す値をパックの中で計算するために使います。JSONのスカラー、式の一覧、または演算子をちょうど1つだけ含むオブジェクトとして書きます。

言語の機能は意図的に絞っています。レビュー担当者がパックを読めるようにするとともに、パックを読み込んだだけでコードが実行されることを防ぐためです。パックの中で関数を定義したり、何かをimportしたりすることはできません。入れ子は32段、正規表現は256文字までに制限され、未知の演算子や関数はパックの読み込み時に拒否されます。インストール済みのバージョンで使える演算子と関数は、`verigate functions`で確認できます。

演算子とその値は次のとおりです。

| 演算子 | 値 |
| --- | --- |
| `const` | リテラル（一覧やオブジェクトをリテラルとして書くときに使う） |
| `input` | ケースの入力から、ドット区切りのパスで取り出した値。値がなければ`default`を使い、`default`の指定もなければオラクルの`Error`になる |
| `param` | 設定（6節） |
| `item` | `map`で処理中の要素の項目（`""`は要素そのもの）。`input`と同様に`default`を指定できる |
| `ref` | 参照モデル（`derive`）の値。`derive: true`の段階で使う |
| `out`、`out_all` | 生成された文書のパスにある、最初の値またはすべての値 |
| `out_attr` | `[path, name]`：パスにある最初の要素の属性（XML） |
| `concat` | 一覧を連結したもの |
| `map` | `{over, do}`：`over`の要素ごとに`do`を評価した結果 |
| `fn` | `{fn, args}`：下記の関数を呼び出した結果 |

`fn`は、先にすべての引数を評価します。そのため`if`でも両方の分岐が必ず評価され、使わない側の分岐で起きたエラーもエラーとして扱われます。

`fn`で呼び出せる関数を次に示します。引数の順序や意味が分かりにくいものは、括弧内に引数を記載しています。

| 分類 | 関数 |
| --- | --- |
| テキスト | `nfkc`（UnicodeのNFKC正規化後に前後の空白を除去）、`lower`、`upper`、`strip`、`len`、`str`、`int`、`join`（要素、区切り）、`slice`（値、開始、終了?）、`chunks`（テキスト、大きさ）、`startswith`、`matches`（テキスト、正規表現）、`digits`（数字だけか）、`has_control`（テキストまたは一覧） |
| 日付 | `valid_date_yyyymmdd`、`iso_date_from_yyyymmdd` |
| 数値（正確な10進数。浮動小数点は使わない） | `decimal`（変換できなければ値なし）、`decimal_minor`（補助単位、小数桁）、`format_minor`（補助単位、小数桁 → テキスト）、`add`、`sub`、`mul`、`sum`、`max`、`min` |
| 論理と比較 | `eq`、`ne`、`lt`、`le`、`gt`、`ge`、`not`、`or`、`any`、`all`、`in`、`not_in`、`if`（条件、真のとき、偽のとき）、`coalesce`、`is_none`、`is_int` |
| 表と集まり | `lookup`（キー、表、既定値?）、`get`（表、キー、既定値）、`unique`、`range` |

このうち、次の2つは使い方に注意してください。

- `matches`が固定するのは先頭だけです。末尾も固定するには、正規表現に`\Z`を付けます。
- `lookup`に既定値を指定していない場合、未知のキーはオラクルの`Error`になります。合格になることはありません。

規則に必要な論理をこれらの関数で表せない場合は、パックにコードを書くのではなく、コアに関数を追加します。この変更にはテストを付け、レビューを受けてください。手間はかかりますが、意図的にそうしています。

## 5. 入力モデル

入力モデルには、どのような入力が妥当かを記述します。verigateはこの記述をもとに、境界ケースと、エージェントが要求できるプローブ（試験の要求）を導出します。ケースを1件ずつ人が考える必要はありません。

`inputs`には次のキーがあります。

- `base`：妥当な入力の例を1件
- `fields`：パスと項目の定義との対応表。`tags[]`や`lines[].qty`のようなパスは、一覧の最初の要素を指す
- `resend_change`（任意）：バリアント`changed`の`resend`プローブで変更する項目

各項目の`rules`には、その項目で確かめる規則を挙げることができ、導出したケースとプローブに引き継がれます。生成される境界値は、項目の型によって決まります。

| 型 | 必須 | 任意 | 導出する境界値 |
| --- | --- | --- | --- |
| `text` | `max_len` | `min_len`（既定は0）、`charsets`（`ascii`、`halfwidth-kana`、`fullwidth-kana`、`latin-accented`。既定は`ascii`） | 文字種ごとに長さ min、max(min, 1)、max、max+1。`min_len`が0より大きければ空白。制御文字 |
| `int` | `min`、`max` | | min、min−1、max、max+1、0 |
| `digits` | `len` | | すべて0、先頭が0、すべて9、1桁不足、1桁超過、数字以外を含む値 |
| `pattern` | `valid`、`invalid` | | 列挙した各値 |
| `enum` | `values` | `invalid` | 有効な各値と不正な各値 |
| `date` | `valid`、`invalid` | | 列挙した各値 |
| `list` | `max_items` | `min_items` | 件数 min、min−1、1、max、max+1。基本の要素を複製して作る |

`verigate derive`を実行すると、項目と境界値の組み合わせごとに1件、さらに基本の入力をそのまま使う1件のケースが生成されます。期待値は参照モデルから得られるため、手で書くものはありません。

`verigate catalog`では、エージェントが要求できる型付きのプローブを導出します。12件を超えるプローブを含む計画は、全体が拒否されます。

## 6. 参加者ごとの設定

銀行、販売者、テナントなどの参加者は、同じインターフェースを使っていても、コード表、通貨の一覧、姓名の順序などのパラメータが異なることがあります。パックの`settings`は既定値にすぎないため、参加者の出力を判定するときは、その参加者の値を次のように渡してください。

- CLI：`verigate judge … --settings '{"name_order": "family_given"}'`（`verigate leaves`でも指定できる）
- Python：`Oracle(pack, golden, settings={"name_order": "family_given"})`

**設定は期待値の一部です**。設定を誤ると、正しいシステムまで壊れているように見えます。顧客APIの例には姓を先に表示するテナントがあり、ビルドが正しくても、既定の設定で判定すると手書きの12件のうち8件が不合格になります。

**上書きは最上位のキー単位で行われます**。渡したキーについては、パックの値が丸ごと置き換わります。表の1項目だけを変えたい場合も、表全体を渡してください。

すべての証拠には、判定に使った設定を`pack_id`、`version`、パックのSHA-256と並べて保存します。設定を変更するときは、規則の変更と同じようにレビューしてください。

## 7. ケース、観測、goldenの期待値

verigateとの受け渡しに使うファイルは3種類です。ケースには送信する内容を、観測にはシステムの動作を記録し、goldenの期待値には必要に応じて期待する結果を手で書きます。ケースと観測は1行に1つのオブジェクトを書くJSON Lines形式、goldenはファイル全体で1つのJSONオブジェクトです。

| 記録 | 形式 |
| --- | --- |
| ケース | `case_id`（または`template_id`）。`input`、手順が複数ある場合は`inputs`と`steps: [{"send": name}, …]`。`kind`（`convert`または`replay`）。任意で`intent`、`rule_ids`、`scenario` |
| 観測 | `{"case_id": …, "observation": {…}}`（下記） |
| golden | `{template_id: {"steps": [{"accepted": true}, {"accepted": false, "reject_reason": "E-ID"}]}}` |

`observation`の中では、パックで宣言したキーの名前を使います（2節）。`outcomes`に当たるキーの下に手順ごとのオブジェクトを1つずつ置き、それぞれに`accepted`、`reason`、`output`に当たるキーを書きます。再送の場合は、`ledger`と`statuses`に当たるキーも追加します。観測のないケースは`Incomplete`として数えられます。

顧客APIのパックでは、これらのキーの名前を`responses`、`ok`、`error`、`body`に変えているため、観測は次のようになります。

```json
{"case_id": "A001", "observation": {"responses": [{"ok": true, "error": null, "body": "{\"id\": \"CUS0001234\", …}"}]}}
```

観測を作るのは、被試験システムを動かす利用者側の実行役（テストランナー）です。同梱の例では、`verigate simulate`がこの役割を担います。

## 8. コマンドライン

| コマンド | 目的 |
| --- | --- |
| `verigate validate PACK` | パックを読み込んで検証し、ID、バージョン、SHA-256、層を表示する |
| `verigate derive PACK [--out FILE]` | 導出した境界スイートを書き出す |
| `verigate catalog PACK [--baseline]` | プローブ目録を表示する。`--baseline`を付けると、AIを使わない固定スイープ（決まったプローブを順に試す計画）も表示する |
| `verigate judge PACK --cases FILE --observations FILE [--golden FILE] [--settings JSON] [--out FILE]` | 記録済みの観測を判定し、要約を表示して判定結果を書き出す |
| `verigate leaves PACK --cases FILE --observations FILE --case-id ID [--golden FILE] [--settings JSON]` | 受理された出力1件を対象に、どの規則にも制約されていない値を調べる（出力リーフの感度） |
| `verigate functions` | 式で使える演算子と関数の一覧を表示する |
| `verigate fetch-schema PACK` | 固定したスキーマを`url`からダウンロードし、ダイジェストを照合する |
| `verigate simulate {orders,api} --build B --cases FILE --out FILE [--settings JSON]` | 同梱のサンプルシステムを動かし、観測を記録する |
| `verigate demo [--domain {orders,api}] [--packs DIR] [--mutation]` | 同梱のパックを使い、全体の流れを実演する |
| `verigate evaluate (--out DIR \| --check DIR) [--only ID] [--packs DIR]` | ツールキット自身の証拠を再生成する。`--check`を付けると、証拠が古い場合に失敗する |

スクリプトやCIのジョブからは、終了コードで結果を判別できます。

| 終了コード | 意味 |
| --- | --- |
| `0` | 成功 |
| `1` | パックが不正、合格しなかったケースがある、または証拠が古い |
| `2` | 使い方の誤り。ソースのチェックアウト以外の場所で実行し、同梱パックが見つからない場合も含む（`--packs`で指定する） |

典型的な使い方は、パックを検証し、ケースを導出し、観測を記録してから判定するという流れです。次の例では、最後のコマンドだけ意図的に誤った設定で判定しているため、終了コード1で終わります。ツールキットのテストでも、`$OUT`を一時ディレクトリに設定し、これらのコマンドを記載どおりに実行しています。

```bash
verigate validate packs/api_v2
verigate functions
verigate derive packs/api_v2 --out "$OUT/derived.jsonl"
verigate simulate api --build v2-1.0 --settings '{"name_order": "family_given"}' --cases packs/api_v2/cases.jsonl --out "$OUT/tenant-jp.jsonl"
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl" --settings '{"name_order": "family_given"}'
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl"  # exit 1: 参加者の設定を誤って判定した
```
