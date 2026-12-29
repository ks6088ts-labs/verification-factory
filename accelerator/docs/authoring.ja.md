# ドメインパックを書く：初めて書く人のためのガイド

[English](./authoring.md) | 日本語

このガイドは、verigateのパックを一度も書いたことがなく、相談できる相手もいない人のためのものである。パックとは、規則をデータとして書いたファイルであり、verigateはこれを使って、システムが出力したものを判定する。このガイドを終えるころには、パックを1つ書き上げ、手書きのケースが見逃す欠陥をそのパックで見つけている。規則の所有者が承認する前に何を確かめるべきかもわかる。

1〜3節では、パックとは何か、内容を誰が決めるのか、各部分がどこから来るのかを説明する。4節は完全なチュートリアルで、空のディレクトリから始める。5〜9節は、後で必要になったときに読む。よくある規則の書き方、エラーメッセージ、レビュー項目、パックの変え方、このガイドの限界を扱う。

チュートリアルは、書かれたとおりに動く。ツールキットの試験は、4節に示すファイルをすべて保存し、`verigate`コマンドと実行役のスクリプトを示した順にすべて実行する。`pack.json`の各断片が、組み立てたファイルと一致することも確かめる。ガイドとコードが食い違えば、ビルドは失敗する。

前後の作業は、他のガイドが扱う。

| ガイド | 使いどころ |
| --- | --- |
| このガイド | 新しいパックを、仕様から最初の判定まで書く |
| [設定ガイド](./configuration.ja.md) | すべてのキー、検査の種類、関数、コマンドの参照資料 |
| [検証ガイド](./verification.ja.md) | 書き上げたパック、そのスイート、AIエージェントが十分かを判断する |
| [同梱パックの作られ方](./bundled-packs.ja.md) | ツールキットに付属する3つのパックの出自を、作例として示す |

## 1. パックとは何か、何ではないか

パックは、**1つのインターフェースについてレビュー済みの仕様を、データとして書いたもの**である。対象は通常、1つの電文種別、1つのファイルレイアウト、1つのAPIリソースのいずれかで、版も1つに決める。パックには次のものを書く。

- 規則。IDを付けた文で書く
- 参照モデル。入力を読み、期待する結果を計算する。拒否すべきかどうか、拒否するならどのコードか、そして期待するすべての出力値である
- 検査。システムの出力を参照モデルと比べる。検査は「スキーマ」「情報の欠落」のような名前の付いた層に分ける
- 入力モデル（任意）。各入力項目の有効な範囲を書く。verigateはここから、境界の試験ケースと、AIエージェントが要求できるプローブ（試験の要求）を導く

次のものをパックに期待してはならない。

- **コード。** パックはPythonを含まず、何もimportできない。
- **実装の写し。** 参照モデルは仕様から書く。被試験システムから書いてはならない。写しでは、システムの誤りまで写り、両者が一致してしまう。
- **規則が正しいことの証明。** パックがあれば、規則をレビューし、実行できる。それが正しい規則かどうかは、規則の所有者が決める。
- **試験の実行役。** verigateは、渡された観測を判定する。観測とは、システムが1つのケースをどう処理したかの記録である。システムを動かして観測を記録するのは、利用者の仕事である（4.11節）。

## 2. 始める前に

### 2.1 役割

次の役割は、1人が複数を兼ねてもよい。ただし例外が1つある。参照モデルを書く人が、手書きのケースの期待値（*golden*）を1人で書いてはならない。同じ人が両方を書くと、仕様の読み違いが両方に入り、どこでも検出されない。

| 役割 | 責任 | 決めること |
| --- | --- | --- |
| 規則の所有者 | インターフェースの意味に責任を持つ（多くはインターフェースの所有者か業務分析の担当者） | 規則の文、拒否コードとその優先順位、仕様の問いへの答え |
| パックの作者 | 仕様を`pack.json`にする | 各規則を検査としてどう表すか、入力モデル |
| 独立したレビュー担当者、またはgoldenの作者 | 仕様と照らしてパックを読む。任意で、参照モデルを見ずにgoldenの期待値を書く | パックの内容が仕様どおりか |
| 実行役の担当者 | 被試験システムを動かし、観測を記録する | ケースをシステムにどう渡し、出力をどう取得するか |
| 承認者 | 判断の材料として証拠を受理する | 準備状況。エージェントやスナップショットの作成者は承認者になれない |

規則の所有者が誰かを決めるまでは、始めてはならない。導出したケースからは、規則の所有者にしか答えられない問いが出てくる（4.13節）。

### 2.2 パックの材料にしてよいもの、してはならないもの

期待値は、試験するシステムから独立していなければならない。次の表は、独立を保てる材料と保てない材料を分けたものである。

| 使ってよい | 使ってはならない |
| --- | --- |
| インターフェース仕様：項目の定義、対応付けの規則、検証の規則とエラーコード | 期待値の出どころとしての、被試験システムのソースコードや出力 |
| インターフェースの所有者が公開する規範的な出力スキーマ（XSDやJSON Schema） | 本番データ、本物の顧客レコード、本物の電文。入力は合成して書く |
| コード表と参加者ごとの設定（通貨、状態コード、氏名の順序） | 誰も文として述べられない規則 |
| 既知の旧来の制約（桁幅、文字種）を、入力モデルへの**入力**として | 旧システムで観察したが、誰も正しいと合意していない挙動 |
| 規則の所有者と記録した問いと答え | LLMが推測した規則。ただし、規則の所有者が他の草案と同じようにレビューしたものは除く |

旧システムの挙動は、どの境界を試すかを選ぶのに役立つ。何が正しいかを決めるのには使わない。たとえば旧システムが氏名を40文字で切り詰めるなら、入力モデルでは40文字と41文字の氏名を試す。新システムが長い氏名を切り詰めるべきか、拒否すべきか、保持すべきかは規則であり、規則の所有者が文にして示す。

### 2.3 パックを書くべきでない場合

起こりうる問題をスキーマと少数の契約テストで扱えるなら、パックは要らない。期待する挙動を入力から計算できない場合も、パックは合わない。どちらの場合も[使うべきでない場面](../README.ja.md#9-使うべきでない場面)を見る。

## 3. パックの各部分はどこから来るか

パックを書いている間は、この表を参照する。各部分について、内容の出どころ、決める人、使ってはならない出どころを示す。

| パックの部分 | 出どころ | 決める人 | 使ってはならない出どころ |
| --- | --- | --- | --- |
| `pack_id`、`version` | 自分たちの命名と版管理の取り決め | パックの作者 | — |
| `x-sources`（任意の注記） | 各規則の根拠となる仕様の節 | パックの作者 | — |
| `rules` | 仕様。検査できる要求1つにつき1文 | 規則の所有者 | 実装 |
| `layers` | 報告で所見をどう分けたいか | パックの作者 | — |
| `settings` | 仕様にあるコード表と上限。参加者ごとの設定 | 規則の所有者（既定値）、参加者（自分の値） | 参加者の値を式に直接書き込むこと |
| `output.schema` | 規範となるスキーマ。SHA-256で固定する | インターフェースの所有者 | 実装の出力から生成したスキーマ |
| `expectation.reject_when` | 仕様の検証規則と、エラーコードの優先順位 | 規則の所有者 | 実装がたまたま確かめている順序 |
| `derive` | 仕様の対応付けの規則 | パックの作者。仕様と照らしてレビューを受ける | 実装のコード |
| `stages`と検査 | 規則1つにつき1つ以上の検査 | パックの作者 | — |
| `inputs` | 仕様にある項目の型、長さ、文字種、コードの一覧と、試す価値のある旧システムの上限 | パックの作者 | 本番データ |
| `cases.jsonl`（任意） | 名前を付けて確かめたい業務のシナリオ | 誰でもよい | — |
| `golden/expectations.json`（任意） | 参照モデルの作者以外が書いた期待結果 | 独立した作者 | 参照モデルや実装 |
| 観測 | 試験の実行役が、被試験システムから記録する | 実行役の担当者 | 手での編集 |

## 4. チュートリアル：請求データの出力のパック

旧システムの請求書の出力を、新しい請求APIへ移すとする。知りたいのは、新システムがすべての請求書を正しく変換するかどうかである。

チュートリアルは4つの段階で進む。仕様を規則にし（4.1、4.2）、パックを書き（4.3〜4.10）、システムの動作を記録し（4.11、4.12）、それを判定する（4.13）。引き渡すものは4.14節にまとめる。

以下のファイルはすべて合成である。verigateをインストールし、空のディレクトリで作業する。インストールするには、ツールキットのルートディレクトリで`pip install -e ".[test]"`を実行するか、パッケージを`pip install`する。パスはすべて、この空のディレクトリからの相対パスである。

### 4.1 出発点の仕様

規則の所有者から次の抜粋を受け取る。実際のプロジェクトでは、版と責任者のある文書になる。その文書を引用し、版をパックに記録する。そうすれば、規則がどの文から来たのかをレビュー担当者が正確にたどれる。

> **請求API v1 インターフェース仕様（チュートリアル用の抜粋）、第1.0版**
>
> §1 **入力。** 旧来の出力は、請求書ごとに1件のレコードを書く。`invoice_no`（"INV"と6桁の数字）、`issued_on`（日付、YYYYMMDD）、`currency`（JPYかUSD）、`amount_minor`（通貨の補助単位での整数、1〜999,999,999）、`customer_name`（NFKC正規化と前後の空白除去の後で1〜40文字）、`memo`（任意の自由文、正規化後に100文字まで）である。
>
> §2 **出力。** 新システムは請求API v1の請求書を返す。JSON Schema `invoice-v1.schema.json`が規範である。`invoiceId`、`issuedOn`、`total.amount`、`total.currency`、`customerName`は必須である。
>
> §3 **検証。** レコードは次の順に確かめ、最初に失敗したもののコードを返す。E-ID（請求書番号）、E-DATE（日付）、E-CUR（通貨）、E-AMT（金額）、E-NAME（顧客名が空か長すぎる）、E-CHAR（氏名かメモに制御文字がある）、E-MEMO（メモが長すぎる）。
>
> §4 **対応付け。** `invoiceId` = `invoice_no`。`issuedOn` = `issued_on`をYYYY-MM-DDにしたもの。`total.amount` = `amount_minor`を通貨の補助単位で表した10進数の文字列で、小数の桁数はちょうどその通貨の桁数（JPYは0、USDは2）。`total.currency` = `currency`。
>
> §5 **テキスト。** `customerName`と`memo`はNFKC正規化し、前後の空白を除く。それ以外に切り詰めたり変えたりすることはない。出力のどのテキストも制御文字を含まない。

### 4.2 要求を1つずつ規則の文にする

仕様を段落ごとに読む。1つの出力で確かめられる要求ごとに規則を1つ書き、層を割り当てる。

JSONを書く**前に**、文を規則の所有者と合意する。完成したパックより、文のほうが議論も修正もしやすいからである。要求を文として書けないなら、それはまだ規則ではない。規則の所有者に戻す。

上の抜粋からは、次の10の規則ができる。

| 仕様 | 規則ID | 層 | 規則の文 | 確かめる手段 |
| --- | --- | --- | --- | --- |
| §2 | BIL-SCH-01 | SCHEMA | The invoice validates against the pinned Billing API v1 JSON Schema（固定した請求API v1のJSON Schemaで妥当である） | 固定したスキーマ |
| §2 | BIL-UR-01 | USAGE | Mandatory fields present: invoiceId, issuedOn, total.amount, total.currency, customerName（必須項目がある） | `present` |
| §4 | BIL-UR-02 | USAGE | total.amount uses exactly the currency's minor-unit decimals（total.amountの小数の桁数がちょうど通貨の補助単位の桁数） | `decimal_places` |
| §5 | BIL-UR-03 | USAGE | No control characters in any text value（どのテキストにも制御文字がない） | `no_control_chars` |
| §4 | BIL-MAP-01 | MAPPING | invoiceId = invoice_no | `equals` |
| §4 | BIL-MAP-02 | MAPPING | issuedOn is issued_on (YYYYMMDD) rendered as YYYY-MM-DD（issuedOnはissued_onをYYYY-MM-DDにしたもの） | `equals` |
| §4 | BIL-MAP-03 | MAPPING | total is amount_minor as an exact decimal in the currency's minor units, with the same currency（totalはamount_minorを通貨の補助単位の正確な10進数にしたもので、通貨は同じ） | `decimal_equals` |
| §5 | BIL-LOSS-01 | LOSS | customerName is the NFKC-normalised customer_name, not truncated or altered（customerNameはNFKC正規化したcustomer_nameで、切り詰めも改変もない） | `preserved` |
| §5 | BIL-LOSS-02 | LOSS | memo is the NFKC-normalised memo, not truncated or altered（memoはNFKC正規化したmemoで、切り詰めも改変もない） | `preserved` |
| §3 | BIL-V-01 | OUTCOME | The record is accepted, or rejected with the first matching error code: E-ID, E-DATE, E-CUR, E-AMT, E-NAME, E-CHAR, E-MEMO（レコードは受理されるか、最初に当てはまるエラーコードで拒否される） | `reject_when` |

規則の文はパックのデータであり、そのまま所見に引用される。そのためパックでは英語のまま書く。括弧内は訳である。

層は自由に決めてよい。ここでは、レビュー担当者が確かめる順に合わせた。

1. 出力の形は正しいか（SCHEMA）
2. 使い方の規則に従っているか（USAGE）
3. 各値は正しく対応付けられているか（MAPPING）
4. 失われたものはないか（LOSS）
5. 受理か拒否かの判断は正しいか（OUTCOME）

そのまま残さなければならない自由文の項目は、すべて損失の規則の対象にする。スキーマに合った出力でも、テキストが失われていることはある。

**終わりの目安：** 確かめられる要求がすべて表の行になり、どの文も規則の所有者と合意できている。

### 4.3 識別情報と出典

ここからパックを書く。4.3〜4.9節では、1つのファイル`invoice_pack/pack.json`を部分ごとに示す。各ブロックは完全なJSONオブジェクトなので、最上位のキーを順にファイルへ加えていく。先に読み通したい場合は、4.10節に完成したファイルがある。

まず、パックの識別情報と、各規則を出典に結び付ける注記を書く。`x-`で始まるキーはローダーが無視する。それでもファイルとそのSHA-256の一部なので、規則と一緒にレビューされ、版管理される。

<!-- fragment: invoice_pack/pack.json -->
```json
{
 "schema": "verigate.pack/v1",
 "pack_id": "invoice-billing-v1-tutorial",
 "version": "0.1.0",
 "status": "draft (tutorial; synthetic)",
 "description": "Legacy invoice export record converted to a Billing API v1 invoice (JSON).",
 "x-sources": {
  "document": "Billing API v1 interface specification (tutorial excerpt), version 1.0",
  "BIL-SCH-01": "§2", "BIL-UR-01": "§2", "BIL-UR-02": "§4", "BIL-UR-03": "§5",
  "BIL-MAP-01": "§4", "BIL-MAP-02": "§4", "BIL-MAP-03": "§4",
  "BIL-LOSS-01": "§5", "BIL-LOSS-02": "§5", "BIL-V-01": "§3"
 }
}
```

パックが草案の間は`0.x`の版を使う。規則の所有者が承認したら`1.0.0`にする（8節）。

### 4.4 規則と層

4.2節の文を、意味を変えずに写す。オラクル（verigateのうち、合否を決める部分）は、報告するすべての所見でこれらの文のいずれかを引用する。宣言していない規則を引用する検査は、ローダーが拒否する。

<!-- fragment: invoice_pack/pack.json -->
```json
{
 "rules": [
  {"rule_id": "BIL-SCH-01", "layer": "SCHEMA", "severity": "critical", "text": "The invoice validates against the pinned Billing API v1 JSON Schema"},
  {"rule_id": "BIL-UR-01", "layer": "USAGE", "severity": "critical", "text": "Mandatory fields present: invoiceId, issuedOn, total.amount, total.currency, customerName"},
  {"rule_id": "BIL-UR-02", "layer": "USAGE", "severity": "critical", "text": "total.amount uses exactly the currency's minor-unit decimals"},
  {"rule_id": "BIL-UR-03", "layer": "USAGE", "severity": "major", "text": "No control characters in any text value"},
  {"rule_id": "BIL-MAP-01", "layer": "MAPPING", "severity": "critical", "text": "invoiceId = invoice_no"},
  {"rule_id": "BIL-MAP-02", "layer": "MAPPING", "severity": "critical", "text": "issuedOn is issued_on (YYYYMMDD) rendered as YYYY-MM-DD"},
  {"rule_id": "BIL-MAP-03", "layer": "MAPPING", "severity": "critical", "text": "total is amount_minor as an exact decimal in the currency's minor units, with the same currency"},
  {"rule_id": "BIL-LOSS-01", "layer": "LOSS", "severity": "critical", "text": "customerName is the NFKC-normalised customer_name, not truncated or altered"},
  {"rule_id": "BIL-LOSS-02", "layer": "LOSS", "severity": "major", "text": "memo is the NFKC-normalised memo, not truncated or altered"},
  {"rule_id": "BIL-V-01", "layer": "OUTCOME", "severity": "critical", "text": "The record is accepted, or rejected with the first matching error code: E-ID, E-DATE, E-CUR, E-AMT, E-NAME, E-CHAR, E-MEMO"}
 ],
 "layers": ["SCHEMA", "USAGE", "MAPPING", "LOSS", "OUTCOME"]
}
```

`severity`はレビュー担当者向けの自由記述で、エンジンは使わない。

### 4.5 設定と、固定したスキーマ

コード表の値や、参加者によって異なる値は`settings`に置く。そうすれば、式を変えずに値だけを変えられる。ここでは、通貨ごとの補助単位の桁数がそれに当たる。式は`{"param": …}`で設定を読む。各参加者は、判定のときに自分の値を渡せる（[参加者ごとの設定](./configuration.ja.md#6-参加者ごとの設定)）。

次に、規範となるスキーマをパックの隣に保存する。

<!-- file: invoice_pack/schemas/invoice-v1.schema.json -->
```json
{
 "$schema": "https://json-schema.org/draft/2020-12/schema",
 "title": "Billing API v1 invoice (tutorial)",
 "type": "object",
 "additionalProperties": false,
 "required": ["invoiceId", "issuedOn", "total", "customerName"],
 "properties": {
  "invoiceId": {"type": "string"},
  "issuedOn": {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
  "total": {
   "type": "object",
   "additionalProperties": false,
   "required": ["amount", "currency"],
   "properties": {
    "amount": {"type": "string", "pattern": "^[0-9]+(\\.[0-9]+)?$"},
    "currency": {"type": "string", "pattern": "^[A-Z]{3}$"}
   }
  },
  "customerName": {"type": "string", "minLength": 1},
  "memo": {"type": "string"}
 }
}
```

パックに記録するため、このファイルのSHA-256を計算する。

```bash
python3 -c "import hashlib; print(hashlib.sha256(open('invoice_pack/schemas/invoice-v1.schema.json', 'rb').read()).hexdigest())"
```

設定とダイジェストをパックに書く。

<!-- fragment: invoice_pack/pack.json -->
```json
{
 "settings": {
  "currencies": {"JPY": 0, "USD": 2}
 },
 "output": {
  "format": "json",
  "aliases": {},
  "schema": {"layer": "SCHEMA", "rule_id": "BIL-SCH-01", "path": "schemas/invoice-v1.schema.json", "sha256": "dce126d86530b29cc7b192a9e32ba82aefaae017a09c903cc2499df57a13a87e"}
 }
}
```

ダイジェストは、スキーマのバイト列を正確に固定する。スキーマが変われば必ずわかる。コマンドは、上のブロックと同じダイジェストを表示するはずである。手元のスキーマが、たとえば改行コードで1バイトでも違えば、ダイジェストも変わる。その場合、SCHEMAの層は`Incomplete`になり、どのケースも合格できない。計算した自分のダイジェストをパックに書く。

スキーマを再配布できない場合は、コミットしない。`output.schema`に`url`を加え、`verigate fetch-schema`で取得する。

### 4.6 参照モデル：拒否

参照モデルは、入力について2つの問いに答える。1つ目は、拒否すべきかどうか、拒否するならどのコードかである。

`reject_when`は、仕様の§3を同じ順序で写したものである。最初に`when`が真になった項目が、期待するコードを決める。どれも真にならなければ、レコードは受理されると期待する。各`when`は[閉じた式言語](./configuration.ja.md#4-式言語)の式で、決められた関数だけを使える。

<!-- fragment: invoice_pack/pack.json -->
```json
{
 "expectation": {
  "layer": "OUTCOME",
  "rule_id": "BIL-V-01",
  "reject_when": [
   {"code": "E-ID", "when": {"fn": "not", "args": [{"fn": "matches", "args": [{"input": "invoice_no"}, "^INV[0-9]{6}\\Z"]}]}},
   {"code": "E-DATE", "when": {"fn": "not", "args": [{"fn": "valid_date_yyyymmdd", "args": [{"input": "issued_on"}]}]}},
   {"code": "E-CUR", "when": {"fn": "not_in", "args": [{"input": "currency"}, {"param": "currencies"}]}},
   {"code": "E-AMT", "when": {"fn": "or", "args": [{"fn": "lt", "args": [{"input": "amount_minor"}, 1]}, {"fn": "gt", "args": [{"input": "amount_minor"}, 999999999]}]}},
   {"code": "E-NAME", "when": {"fn": "or", "args": [{"fn": "not", "args": [{"fn": "nfkc", "args": [{"input": "customer_name"}]}]}, {"fn": "gt", "args": [{"fn": "len", "args": [{"fn": "nfkc", "args": [{"input": "customer_name"}]}]}, 40]}]}},
   {"code": "E-CHAR", "when": {"fn": "has_control", "args": [[{"input": "customer_name"}, {"input": "memo", "default": ""}]]}},
   {"code": "E-MEMO", "when": {"fn": "gt", "args": [{"fn": "len", "args": [{"fn": "nfkc", "args": [{"input": "memo", "default": ""}]}]}, 100]}}
  ]
 }
}
```

間違えやすい点が3つある。

- **順序には意味がある。** 日付と通貨の両方が不正なレコードは、E-DATEで拒否されると期待する。仕様が日付を先に確かめるからである。
- **`matches`は先頭だけに固定される。** 末尾も固定するには、パターンを`\Z`で終える。JSONの中では`\\Z`と書く。これがないと、余分な桁のある請求書番号も一致してしまう。
- **任意の入力には既定値が要る。** `{"input": "memo", "default": ""}`は、メモがないときに空として扱う。§1がメモを任意と定めているからである。

**ここまでの確認：** `verigate validate invoice_pack`を実行する。必須のキーがそろったので、`"valid": true`、規則10、検査0と表示されるはずである。

### 4.7 参照モデル：期待する値

2つ目の問いは、出力にどの値が入るべきかである。`derive`には、期待する出力値ごとに名前付きの式を1つ書く。出どころは仕様の§4と§5である。どの式も、新システムのコードではなく仕様を読んで書く。

<!-- fragment: invoice_pack/pack.json -->
```json
{
 "derive": {
  "InvoiceId": {"input": "invoice_no"},
  "IssuedOn": {"fn": "iso_date_from_yyyymmdd", "args": [{"input": "issued_on"}]},
  "Amount": {"fn": "decimal_minor", "args": [{"input": "amount_minor"}, {"fn": "lookup", "args": [{"input": "currency"}, {"param": "currencies"}]}]},
  "Currency": {"input": "currency"},
  "CustomerName": {"fn": "nfkc", "args": [{"input": "customer_name"}]},
  "Memo": {"fn": "nfkc", "args": [{"input": "memo", "default": ""}]}
 }
}
```

金額には正確な10進数を使う。式言語に浮動小数点はない。

### 4.8 検査

検査は、システムが出力したものを参照モデルと比べる。出力は`{"out": "path"}`で、参照モデルは`{"ref": …}`で読む。

検査は段階にまとめ、段階は順に実行される。`"derive": true`の段階では、検査の前に参照モデルが計算される。`ref`を使う検査は、すべてこの段階に置く。

どの検査も、規則を1つと層を1つ引用する。どの規則にも少なくとも1つの検査を書く。例外は2つで、スキーマの規則は`output.schema`が、結果の規則は`reject_when`が確かめる。

<!-- fragment: invoice_pack/pack.json -->
```json
{
 "stages": [
  {
   "name": "usage",
   "checks": [
    {"type": "present", "rule_id": "BIL-UR-01", "layer": "USAGE", "fields": {"invoiceId": {"out": "invoiceId"}, "issuedOn": {"out": "issuedOn"}, "total.amount": {"out": "total.amount"}, "total.currency": {"out": "total.currency"}, "customerName": {"out": "customerName"}}},
    {"type": "decimal_places", "rule_id": "BIL-UR-02", "layer": "USAGE", "field": "total.amount", "value": {"out": "total.amount"}, "places": {"fn": "get", "args": [{"param": "currencies"}, {"fn": "or", "args": [{"out": "total.currency"}, ""]}, 2]}},
    {"type": "no_control_chars", "rule_id": "BIL-UR-03", "layer": "USAGE"}
   ]
  },
  {
   "name": "mapping",
   "derive": true,
   "checks": [
    {"type": "equals", "rule_id": "BIL-MAP-01", "layer": "MAPPING", "field": "invoiceId", "expected": {"ref": "InvoiceId"}, "actual": {"out": "invoiceId"}},
    {"type": "equals", "rule_id": "BIL-MAP-02", "layer": "MAPPING", "field": "issuedOn", "expected": {"ref": "IssuedOn"}, "actual": {"out": "issuedOn"}},
    {"type": "decimal_equals", "rule_id": "BIL-MAP-03", "layer": "MAPPING", "field": "total", "amount": {"out": "total.amount"}, "currency": {"out": "total.currency"}, "expected_amount": {"ref": "Amount"}, "expected_currency": {"ref": "Currency"}}
   ]
  },
  {
   "name": "loss",
   "derive": true,
   "checks": [
    {"type": "preserved", "rule_id": "BIL-LOSS-01", "layer": "LOSS", "field": "customerName", "expected": {"ref": "CustomerName"}, "actual": {"fn": "or", "args": [{"out": "customerName"}, ""]}},
    {"type": "preserved", "rule_id": "BIL-LOSS-02", "layer": "LOSS", "field": "memo", "expected": {"ref": "Memo"}, "actual": {"fn": "or", "args": [{"out": "memo"}, ""]}}
   ]
  }
 ]
}
```

損失の段階では、次の2点が重要である。

- `{"fn": "or", "args": [{"out": "memo"}, ""]}`は、メモがないときに空として扱う。そのため、システムは空のメモを省いてよい。空でないメモが欠けていれば、切り詰めとして報告される。
- `preserved`は、切り詰めなのか、それ以外の変更なのかを所見に示す。開発者には「等しくない」よりも役に立つ。

**ここまでの確認：** もう一度検証する。今度は検査が8つ表示されるはずである。4.2節の10の規則から上の例外2つを除き、規則ごとに検査が1つある。

### 4.9 入力モデル

ここまでで、パックはケースを判定できるようになった。ただし、ケースはまだ誰かが考えなければならない。入力モデルを書くと、verigateが境界のケースを導く。そのため、誰もケースを書かなかった欠陥も見つけられる。

まず、妥当な入力を1つ`base`として宣言する。次に、各項目に、§1にある型と上限・下限を書く。その項目が確かめる規則も挙げる。導出したケースとプローブが、その規則を引用するからである。型ごとに生成される境界値は[入力モデルの参照](./configuration.ja.md#5-入力モデル)にある。

<!-- fragment: invoice_pack/pack.json -->
```json
{
 "inputs": {
  "base": {"invoice_no": "INV000123", "issued_on": "20261102", "currency": "USD", "amount_minor": 125050, "customer_name": "Seto Ceramics", "memo": "Thank you for your order"},
  "fields": {
   "invoice_no": {"type": "pattern", "valid": ["INV999999"], "invalid": ["INV12345", "inv000123", "INV0001234"], "rules": ["BIL-V-01", "BIL-MAP-01"]},
   "issued_on": {"type": "date", "valid": ["20240229", "19991231"], "invalid": ["20230229", "20261301", "2026110"], "rules": ["BIL-V-01", "BIL-MAP-02"]},
   "currency": {"type": "enum", "values": ["JPY", "USD"], "invalid": ["EUR"], "rules": ["BIL-V-01", "BIL-MAP-03", "BIL-UR-02"]},
   "amount_minor": {"type": "int", "min": 1, "max": 999999999, "rules": ["BIL-V-01", "BIL-MAP-03"]},
   "customer_name": {"type": "text", "min_len": 1, "max_len": 40, "charsets": ["ascii", "fullwidth-kana"], "rules": ["BIL-V-01", "BIL-LOSS-01"]},
   "memo": {"type": "text", "min_len": 0, "max_len": 100, "charsets": ["ascii", "latin-accented"], "rules": ["BIL-V-01", "BIL-LOSS-02"]}
  }
 }
}
```

`valid`と`invalid`の例は、仕様の境目から選ぶ。うるう日、13月、7桁の日付、大文字が必要なところの小文字などである。`charsets`は、参加者が実際に送ってくる文字から選ぶ。

### 4.10 パックを組み立てて検証する

完成したファイルを示す。上の断片を順に合わせたものである。

<!-- file: invoice_pack/pack.json -->
```json
{
 "schema": "verigate.pack/v1",
 "pack_id": "invoice-billing-v1-tutorial",
 "version": "0.1.0",
 "status": "draft (tutorial; synthetic)",
 "description": "Legacy invoice export record converted to a Billing API v1 invoice (JSON).",
 "x-sources": {
  "document": "Billing API v1 interface specification (tutorial excerpt), version 1.0",
  "BIL-SCH-01": "§2", "BIL-UR-01": "§2", "BIL-UR-02": "§4", "BIL-UR-03": "§5",
  "BIL-MAP-01": "§4", "BIL-MAP-02": "§4", "BIL-MAP-03": "§4",
  "BIL-LOSS-01": "§5", "BIL-LOSS-02": "§5", "BIL-V-01": "§3"
 },
 "rules": [
  {"rule_id": "BIL-SCH-01", "layer": "SCHEMA", "severity": "critical", "text": "The invoice validates against the pinned Billing API v1 JSON Schema"},
  {"rule_id": "BIL-UR-01", "layer": "USAGE", "severity": "critical", "text": "Mandatory fields present: invoiceId, issuedOn, total.amount, total.currency, customerName"},
  {"rule_id": "BIL-UR-02", "layer": "USAGE", "severity": "critical", "text": "total.amount uses exactly the currency's minor-unit decimals"},
  {"rule_id": "BIL-UR-03", "layer": "USAGE", "severity": "major", "text": "No control characters in any text value"},
  {"rule_id": "BIL-MAP-01", "layer": "MAPPING", "severity": "critical", "text": "invoiceId = invoice_no"},
  {"rule_id": "BIL-MAP-02", "layer": "MAPPING", "severity": "critical", "text": "issuedOn is issued_on (YYYYMMDD) rendered as YYYY-MM-DD"},
  {"rule_id": "BIL-MAP-03", "layer": "MAPPING", "severity": "critical", "text": "total is amount_minor as an exact decimal in the currency's minor units, with the same currency"},
  {"rule_id": "BIL-LOSS-01", "layer": "LOSS", "severity": "critical", "text": "customerName is the NFKC-normalised customer_name, not truncated or altered"},
  {"rule_id": "BIL-LOSS-02", "layer": "LOSS", "severity": "major", "text": "memo is the NFKC-normalised memo, not truncated or altered"},
  {"rule_id": "BIL-V-01", "layer": "OUTCOME", "severity": "critical", "text": "The record is accepted, or rejected with the first matching error code: E-ID, E-DATE, E-CUR, E-AMT, E-NAME, E-CHAR, E-MEMO"}
 ],
 "layers": ["SCHEMA", "USAGE", "MAPPING", "LOSS", "OUTCOME"],
 "settings": {
  "currencies": {"JPY": 0, "USD": 2}
 },
 "output": {
  "format": "json",
  "aliases": {},
  "schema": {"layer": "SCHEMA", "rule_id": "BIL-SCH-01", "path": "schemas/invoice-v1.schema.json", "sha256": "dce126d86530b29cc7b192a9e32ba82aefaae017a09c903cc2499df57a13a87e"}
 },
 "expectation": {
  "layer": "OUTCOME",
  "rule_id": "BIL-V-01",
  "reject_when": [
   {"code": "E-ID", "when": {"fn": "not", "args": [{"fn": "matches", "args": [{"input": "invoice_no"}, "^INV[0-9]{6}\\Z"]}]}},
   {"code": "E-DATE", "when": {"fn": "not", "args": [{"fn": "valid_date_yyyymmdd", "args": [{"input": "issued_on"}]}]}},
   {"code": "E-CUR", "when": {"fn": "not_in", "args": [{"input": "currency"}, {"param": "currencies"}]}},
   {"code": "E-AMT", "when": {"fn": "or", "args": [{"fn": "lt", "args": [{"input": "amount_minor"}, 1]}, {"fn": "gt", "args": [{"input": "amount_minor"}, 999999999]}]}},
   {"code": "E-NAME", "when": {"fn": "or", "args": [{"fn": "not", "args": [{"fn": "nfkc", "args": [{"input": "customer_name"}]}]}, {"fn": "gt", "args": [{"fn": "len", "args": [{"fn": "nfkc", "args": [{"input": "customer_name"}]}]}, 40]}]}},
   {"code": "E-CHAR", "when": {"fn": "has_control", "args": [[{"input": "customer_name"}, {"input": "memo", "default": ""}]]}},
   {"code": "E-MEMO", "when": {"fn": "gt", "args": [{"fn": "len", "args": [{"fn": "nfkc", "args": [{"input": "memo", "default": ""}]}]}, 100]}}
  ]
 },
 "derive": {
  "InvoiceId": {"input": "invoice_no"},
  "IssuedOn": {"fn": "iso_date_from_yyyymmdd", "args": [{"input": "issued_on"}]},
  "Amount": {"fn": "decimal_minor", "args": [{"input": "amount_minor"}, {"fn": "lookup", "args": [{"input": "currency"}, {"param": "currencies"}]}]},
  "Currency": {"input": "currency"},
  "CustomerName": {"fn": "nfkc", "args": [{"input": "customer_name"}]},
  "Memo": {"fn": "nfkc", "args": [{"input": "memo", "default": ""}]}
 },
 "stages": [
  {
   "name": "usage",
   "checks": [
    {"type": "present", "rule_id": "BIL-UR-01", "layer": "USAGE", "fields": {"invoiceId": {"out": "invoiceId"}, "issuedOn": {"out": "issuedOn"}, "total.amount": {"out": "total.amount"}, "total.currency": {"out": "total.currency"}, "customerName": {"out": "customerName"}}},
    {"type": "decimal_places", "rule_id": "BIL-UR-02", "layer": "USAGE", "field": "total.amount", "value": {"out": "total.amount"}, "places": {"fn": "get", "args": [{"param": "currencies"}, {"fn": "or", "args": [{"out": "total.currency"}, ""]}, 2]}},
    {"type": "no_control_chars", "rule_id": "BIL-UR-03", "layer": "USAGE"}
   ]
  },
  {
   "name": "mapping",
   "derive": true,
   "checks": [
    {"type": "equals", "rule_id": "BIL-MAP-01", "layer": "MAPPING", "field": "invoiceId", "expected": {"ref": "InvoiceId"}, "actual": {"out": "invoiceId"}},
    {"type": "equals", "rule_id": "BIL-MAP-02", "layer": "MAPPING", "field": "issuedOn", "expected": {"ref": "IssuedOn"}, "actual": {"out": "issuedOn"}},
    {"type": "decimal_equals", "rule_id": "BIL-MAP-03", "layer": "MAPPING", "field": "total", "amount": {"out": "total.amount"}, "currency": {"out": "total.currency"}, "expected_amount": {"ref": "Amount"}, "expected_currency": {"ref": "Currency"}}
   ]
  },
  {
   "name": "loss",
   "derive": true,
   "checks": [
    {"type": "preserved", "rule_id": "BIL-LOSS-01", "layer": "LOSS", "field": "customerName", "expected": {"ref": "CustomerName"}, "actual": {"fn": "or", "args": [{"out": "customerName"}, ""]}},
    {"type": "preserved", "rule_id": "BIL-LOSS-02", "layer": "LOSS", "field": "memo", "expected": {"ref": "Memo"}, "actual": {"fn": "or", "args": [{"out": "memo"}, ""]}}
   ]
  }
 ],
 "inputs": {
  "base": {"invoice_no": "INV000123", "issued_on": "20261102", "currency": "USD", "amount_minor": 125050, "customer_name": "Seto Ceramics", "memo": "Thank you for your order"},
  "fields": {
   "invoice_no": {"type": "pattern", "valid": ["INV999999"], "invalid": ["INV12345", "inv000123", "INV0001234"], "rules": ["BIL-V-01", "BIL-MAP-01"]},
   "issued_on": {"type": "date", "valid": ["20240229", "19991231"], "invalid": ["20230229", "20261301", "2026110"], "rules": ["BIL-V-01", "BIL-MAP-02"]},
   "currency": {"type": "enum", "values": ["JPY", "USD"], "invalid": ["EUR"], "rules": ["BIL-V-01", "BIL-MAP-03", "BIL-UR-02"]},
   "amount_minor": {"type": "int", "min": 1, "max": 999999999, "rules": ["BIL-V-01", "BIL-MAP-03"]},
   "customer_name": {"type": "text", "min_len": 1, "max_len": 40, "charsets": ["ascii", "fullwidth-kana"], "rules": ["BIL-V-01", "BIL-LOSS-01"]},
   "memo": {"type": "text", "min_len": 0, "max_len": 100, "charsets": ["ascii", "latin-accented"], "rules": ["BIL-V-01", "BIL-LOSS-02"]}
  }
 }
}
```

検証し、式で使える関数も一覧にする。

```bash
verigate validate invoice_pack
verigate functions
```

**成功の目安：** `validate`が、`"valid": true`、パックのID、版、SHA-256、規則10、検査8、層を表示する。`"valid": false`と表示されたら、`error`が直す場所を示している（6節）。`functions`は、使ってよいすべての演算子と関数を表示する。

ここでわかるのは、verigateがパックを読み込めることである。仕様どおりの内容かどうかはまだわからない。それを次の手順で確かめる。

### 4.11 手書きのケースと、手で書く最初の観測

手書きのケースは、名前を付けて確かめたいシナリオである。1行が1つのケースになる。`rule_ids`と`intent`は読み手のためのものである。期待する結果はここには書かない。やはり参照モデルから得る。

<!-- file: cases.jsonl -->
```json
{"case_id": "C001", "kind": "convert", "intent": "standard USD invoice", "rule_ids": ["BIL-MAP-01", "BIL-MAP-03"], "input": {"invoice_no": "INV000123", "issued_on": "20261102", "currency": "USD", "amount_minor": 125050, "customer_name": "Seto Ceramics", "memo": "Thank you for your order"}}
{"case_id": "C002", "kind": "convert", "intent": "JPY amount has no decimals", "rule_ids": ["BIL-MAP-03", "BIL-UR-02"], "input": {"invoice_no": "INV000124", "issued_on": "20261102", "currency": "JPY", "amount_minor": 98000, "customer_name": "Seto Ceramics", "memo": ""}}
{"case_id": "C003", "kind": "convert", "intent": "unsupported currency is rejected", "rule_ids": ["BIL-V-01"], "input": {"invoice_no": "INV000125", "issued_on": "20261102", "currency": "EUR", "amount_minor": 4200, "customer_name": "Seto Ceramics", "memo": ""}}
{"case_id": "C004", "kind": "convert", "intent": "full-width kana customer name", "rule_ids": ["BIL-LOSS-01"], "input": {"invoice_no": "INV000126", "issued_on": "20261102", "currency": "JPY", "amount_minor": 5000, "customer_name": "セトセラミックス", "memo": "Delivered to loading bay 2"}}
```

観測は、システムが1つのケースをどう処理したかの記録である。既定の観測のキーでは、`outcomes`の下に手順ごとの項目を1つ置き、`accepted`、`reject_reason`、`output`を書く。

`output`には、システムが出力したテキストをそのまま記録する。いったんオブジェクトにして書き直したものを記録してはならない。判定したいのは、実際に送られるはずのバイト列だからである。`verigate leaves`（4.13節）もテキストを必要とする。

形式を確かめるため、最初の1件は手で書く。

<!-- file: first-observation.jsonl -->
```json
{"case_id": "C001", "observation": {"outcomes": [{"accepted": true, "reject_reason": null, "output": "{\"invoiceId\": \"INV000123\", \"issuedOn\": \"2026-11-02\", \"total\": {\"amount\": \"1250.50\", \"currency\": \"USD\"}, \"customerName\": \"Seto Ceramics\", \"memo\": \"Thank you for your order\"}"}]}}
```

これを判定する。4件のうち3件にはまだ観測がないので、このコマンドは終了コード1で終わるのが正しい。

```bash
verigate judge invoice_pack --cases cases.jsonl --observations first-observation.jsonl  # exit 1: 3件のケースが観測されていない
```

**成功の目安：** 要約が`Passed: 1`と`Incomplete: 3`になり、`not_observed`にC002〜C004が並ぶ。観測のないケースは、決して合格として扱わない。こうしてverigateは、「実行していない」が「問題ない」に見えることを防ぐ。

### 4.12 システムから観測を記録する

実際のプロジェクトでは、実行役の担当者が小さなプログラムを書く。各ケースの入力を被試験システムに送り、出力を記録するプログラムである。

ここでのシステムは、仕様に従う数行のPythonである。ビルドは2つある。

- 参照ビルド。正しいと考えているもの
- 候補ビルド。旧システムの60文字幅のメモ欄をそのまま写したもの。これが、これから見つける欠陥である

次を`run_reference.py`として保存する。

<!-- file: run_reference.py -->
```python
"""A stand-in for your system under test and your test runner. Replace convert() with a call to your system."""

import json
import re
import unicodedata
from datetime import datetime
from decimal import Decimal

CURRENCIES = {"JPY": 0, "USD": 2}


def nfkc(s):
    return unicodedata.normalize("NFKC", s).strip()


def has_control(s):
    return any(unicodedata.category(c) == "Cc" for c in s)


def valid_date(s):
    try:
        datetime.strptime(s, "%Y%m%d")
    except ValueError:
        return False
    return len(s) == 8


def convert(record, memo_column=None):
    """Returns (accepted, error code, output text). memo_column simulates a legacy column width."""
    memo = record.get("memo", "")
    if not re.fullmatch(r"INV[0-9]{6}", record["invoice_no"]):
        return False, "E-ID", None
    if not valid_date(record["issued_on"]):
        return False, "E-DATE", None
    if record["currency"] not in CURRENCIES:
        return False, "E-CUR", None
    if not 1 <= record["amount_minor"] <= 999_999_999:
        return False, "E-AMT", None
    name = nfkc(record["customer_name"])
    if not name or len(name) > 40:
        return False, "E-NAME", None
    if has_control(record["customer_name"]) or has_control(memo):
        return False, "E-CHAR", None
    if len(nfkc(memo)) > 100:
        return False, "E-MEMO", None
    places = CURRENCIES[record["currency"]]
    invoice = {
        "invoiceId": record["invoice_no"],
        "issuedOn": f"{record['issued_on'][:4]}-{record['issued_on'][4:6]}-{record['issued_on'][6:]}",
        "total": {"amount": f"{Decimal(record['amount_minor']).scaleb(-places):.{places}f}", "currency": record["currency"]},
        "customerName": name,
        "memo": nfkc(memo)[:memo_column] if memo_column else nfkc(memo),
    }
    return True, None, json.dumps(invoice, ensure_ascii=False)


def record_observations(cases_file, out_file, **build):
    with open(cases_file, encoding="utf-8") as src, open(out_file, "w", encoding="utf-8") as out:
        for line in src:
            case = json.loads(line)
            accepted, error, output = convert(case["input"], **build)
            observation = {"outcomes": [{"accepted": accepted, "reject_reason": error, "output": output}]}
            out.write(json.dumps({"case_id": case["case_id"], "observation": observation}, ensure_ascii=False) + "\n")


for suite in ("cases", "derived"):
    record_observations(f"{suite}.jsonl", f"reference-{suite}.jsonl")
    record_observations(f"{suite}.jsonl", f"candidate-{suite}.jsonl", memo_column=60)
```

実行役は、ケースのファイルを2つ読む。自分で書いた`cases.jsonl`と、verigateが入力モデルから導く`derived.jsonl`である。そこで、先に境界スイートを導き、それからスクリプトを実行する。

```bash
verigate derive invoice_pack --out derived.jsonl
python run_reference.py
```

**成功の目安：** `derive`が35件のケースを報告し、スクリプトが`reference-cases.jsonl`、`reference-derived.jsonl`、`candidate-cases.jsonl`、`candidate-derived.jsonl`の4つのファイルを書き出している。

導出したケースの1件目は、基本の入力そのものである。残りはどれも、基本の入力の1項目だけを境界値に変えている。うるう日、0と1,000,000,000の金額、41文字の氏名、100文字と101文字のメモ、制御文字などである。どれにも手書きの期待値はない。判定のときに参照モデルが与える。

### 4.13 判定する：まず参照ビルド、次に候補

候補より先に、参照ビルドを判定する。正しいと考えているビルドが合格しなければ、まずその理由を調べる必要がある。それがわかるまでは、候補が不合格になっても意味を読み取りにくい。

```bash
verigate judge invoice_pack --cases cases.jsonl --observations reference-cases.jsonl
verigate judge invoice_pack --cases derived.jsonl --observations reference-derived.jsonl
verigate judge invoice_pack --cases cases.jsonl --observations candidate-cases.jsonl
verigate judge invoice_pack --cases derived.jsonl --observations candidate-derived.jsonl --out candidate-verdicts.jsonl  # exit 1: メモ欄の切り詰めが見つかる
```

終了コード1で終わるのは、最後のコマンドだけのはずである。それぞれの実行からわかることは次のとおりである。

| 実行 | 結果 | わかること |
| --- | --- | --- |
| 手書きのケース、参照ビルド | 4件合格 | 名前を付けたシナリオで、参照モデルとビルドが一致する |
| 導出したケース、参照ビルド | 35件合格 | 宣言したすべての境界でも一致する。ここで合格しないケースは**仕様の問い**である（後述） |
| 手書きのケース、候補ビルド | 4件合格 | 名前を付けたシナリオのメモは60文字より短いので、欠陥が見えない |
| 導出したケース、候補ビルド | 33件合格、2件不合格 | 100文字のメモ（ASCIIとアクセント付きラテン文字）が60文字に切られる |

最後の2行を比べてほしい。同じ欠陥のあるビルドが、手書きのケースにはすべて合格し、導出したケースのうち2件で不合格になった。欠陥が見えたのは、メモは100文字まで入ると入力モデルに書いたからである。

`candidate-verdicts.jsonl`の不合格のケースは、規則を引用し、何が起きたかを示す。

```json
{"rule_id": "BIL-LOSS-02", "layer": "LOSS", "field": "memo", "kind": "truncated", "expected": "len=100", "actual": "len=60"}
```

**正しいと考えているビルドで、導出したケースが不合格になった場合、** そのケースを削除してはならない。ビルドに合わせてパックを変えてもならない。考えられるのは、ビルドに欠陥があるか、仕様がその境目について何も定めていないか（たとえば41文字の氏名をどう扱うか）のどちらかである。規則の所有者に相談する。その答えはたいてい、次の版のパックで新しい規則か新しい拒否コードになる。

最後に、どの出力値もいずれかの規則に拘束されていることを確かめる。

```bash
verigate leaves invoice_pack --cases cases.jsonl --observations reference-cases.jsonl --case-id C001
```

このコマンドは、受理された1つの出力のリーフ（末端の値）を1つずつ変え、変えても合格するリーフを報告する。**成功の目安：** リーフが6つあり、6つとも拘束され、`unconstrained`の一覧が空になる。自分のパックで拘束されていないリーフが見つかったら、正当な理由があるもの（たとえば生成された時刻）か、規則が足りないしるしである。

### 4.14 引き渡すもの

次のものを引き渡せれば、草案はレビューに出せる。

1. `invoice_pack/`（パックとそのスキーマ）。`verigate validate`が表示する`pack_id`、`version`、SHA-256を添える
2. 4.2節の規則の表と、その仕様の引用。パックの中では`x-sources`が同じ内容を示す
3. 4.13節の結果と、未解決の仕様の問いの一覧
4. 判定に使った参加者の設定（パックの既定値と違うものがある場合）

ここから先は[検証ガイド](./verification.ja.md)に進む。変異（正しいコードに加えた小さな変更）でオラクルを測る方法、判定の一致を固定する方法、AIエージェントを導出した基準線と比べる方法、人に証拠を引き渡す方法を扱う。

## 5. よくある規則の書き方

チュートリアルになかったものが仕様に出てきたら、ここを見る。どのパターンも同梱のパックで使っている。前後の文脈はパックを開いて確かめる。

| 仕様にある要求 | パターン | 例 |
| --- | --- | --- |
| コードを表で変換する | 表を`settings`に置き、`{"fn": "lookup", "args": [{"input": "status_code"}, {"param": "status_map"}]}`で読む。未知のコードは先に`not_in`で拒否する | [api_v2](../packs/api_v2/pack.json)の`Status` |
| 補助単位で表した金額 | `derive`で`decimal_minor`、検査で`decimal_equals`と`decimal_places` | api_v2の`Balance`、[orders_edi](../packs/orders_edi/pack.json)の`Total` |
| 繰り返す行の合計 | `{"fn": "sum", "args": [{"map": {"over": {"input": "lines"}, "do": {"fn": "mul", "args": [{"item": "qty"}, {"item": "unit_price_minor"}]}}}]}` | orders_ediの`Total` |
| 書式を変える値（日付、郵便番号） | `iso_date_from_yyyymmdd`。`slice`と`join` | api_v2の`OpenedOn`、orders_ediの`PostalCode` |
| 自由文を失ってはならない | すべての自由文の項目に`preserved`。あふれる可能性があれば`stuffing`も加える（下記） | [payments_iso20022](../packs/payments_iso20022/pack.json)の`MAP-RMT-01` |
| 検証の順序がエラーコードを決める | 仕様の順に`reject_when`を書く | すべての同梱パック |
| 任意の入力 | `{"input": "memo", "default": ""}` | このチュートリアル |
| 参加者ごとの値（氏名の順序、通貨） | `settings`のキーにして`param`で読む。`--settings`で判定し、その値を証拠とともに記録する | api_v2の`name_order` |
| 値の一覧を順序どおりに保つ | 入力の項目の型を`list`にする（要素には`name[]`）。`preserved`は一覧を要素ごとに比べる。`max_count`で件数を制限する | api_v2の`tags` |
| 再送で2件目のレコードを作ってはならない | `expectation.idempotency`と`replay`の節 | orders_edi |
| XMLの出力 | `output.format: "xml"`、`namespace`、長いパスには`aliases` | payments_iso20022 |
| 旧来の固定長やコードページの形式 | 実行役の中で旧来のレコードをJSONに解析し、その桁幅と文字種を入力モデルに書く。パックは、解析した入力と新しい出力を判定する | orders_edi（固定長の「ORD-1」） |

このうち2つは、もう少し説明が要る。

- **未知のコード。** 既定値がなければ、`lookup`は未知のキーをオラクルの`Error`にし、決して合格にしない。拒否されるという期待は`reject_when`で書く必要がある。そのため、未知のコードを先に拒否する。
- **あふれたテキスト。** 長いテキストの続きを別の要素に入れてよいと、仕様が認めていることがある。その場合は、要素を連結して比べる。`stuffing`を加えると、無関係な要素に押し込まれたテキストを検出できる。

決められた関数では表せない論理が規則に必要になっても、誰もレビューできない長い式をつないで回避してはならない。コアに関数を加えるよう依頼する。その変更は試験を付けてレビューする。パックにコードを置くことはない。

## 6. ローダーのエラーとその意味

ローダーはファイル全体を確かめ、最初の問題で止まる。場所はメッセージに示される。直したら、もう一度`verigate validate`を実行する。その後ろに別の問題が隠れていることもある。

| メッセージ（例） | 原因 | 直し方 |
| --- | --- | --- |
| `unknown top-level keys ['stage']` | キーの綴りの誤り | [設定ガイド](./configuration.ja.md#2-packjsonのキー)のキー名を使う。注記は`x-`で始める |
| `stages[0].checks[1]: unknown keys ['place']` | 検査のキーの綴りの誤り。検査は`x-`のキーを受け付けない | 必須と任意のキーは[検査の種類](./configuration.ja.md#3-検査の種類)にある |
| `stages[0].checks[0]: undeclared rule 'BIL-UR-9'` | `rules`にない規則を検査が引用している | 先に規則を宣言するか、IDを直す |
| `rule BIL-UR-01: undeclared layer 'USE'` | 層が`layers`にない | `layers`に加えるか、名前を直す |
| `derive.Amount: unknown function 'decimalminor'` | 関数の一覧にない | `verigate functions`が名前を表示する |
| `inputs.fields.memo: missing ['max_len']` | 項目の型に必須のキーがない | [入力モデル](./configuration.ja.md#5-入力モデル)を見る |
| `expectation cites an undeclared layer or rule` | `expectation.layer`か`rule_id`が宣言されていない | 両方を宣言する |

判定のときに初めて現れる問題もある。これらはローダーのエラーではなく、判定に報告される。

- スキーマが欠けているか改変されていれば、スキーマの層は`Incomplete`になる。
- `default`のない入力パスが欠けているか、`lookup`に未知のキーが来れば、その層は`Error`になり、ケースは`Incomplete`になる。

どちらも、ケースを合格にすることは決してない。

## 7. 規則の所有者が承認する前のレビュー項目

- [ ] すべての規則の文を、仕様の節までたどれる（`x-sources`）。規則の所有者が、そのすべてを読んでいる。
- [ ] スキーマと結果の規則を除き、どの規則にも少なくとも1つの検査がある。どの検査も、自分が確かめる規則を引用している。
- [ ] `reject_when`は、仕様の優先順位どおりにコードを並べている。
- [ ] `derive`の式は、どれも仕様から書いた。作者以外の人が、仕様と照らして読んだ。
- [ ] 自由文の出力項目には、すべて`preserved`の検査がある。
- [ ] スキーマはダイジェストで固定してある。基本の入力を判定すると、スキーマの層に合格する。
- [ ] 入力モデルは、仕様が制約するすべての入力項目を、その上限と文字種とともに扱っている。
- [ ] 導出したケースは、すべて参照ビルドで合格する。合格しないものは、欠陥か仕様の問いとして、担当者とともに記録している。
- [ ] `verigate leaves`が、理由を説明できない拘束されていないリーフを報告しない。
- [ ] 既定値と異なる参加者の設定を、パックの版と並べて書き留めている。

## 8. 後でパックを変える

判定は、どの規則で出したのかがわからなければ解釈できない。そのため、パックを変えるときは必ず、識別情報、レビュー、新しい証拠が必要になる。

- **どの証拠にも、パックの識別情報を記録する。** `pack_id`、`version`、SHA-256の3つすべてである。
- **規則の文、`reject_when`、`derive`、検査、設定の既定値への変更は、どれも規則の変更として扱う。** 新しい版と新しい証拠を用意し、規則の所有者に差分をレビューしてもらう。
- **入力モデルの変更も記録する。** 項目や値を加えると、導出されるケースが変わる。
- **承認済みのパックは、変える前に判定を固定する。** 幅広いケースを使い、新しい版が同じ判定を再現することを求める。意図した規則の変更で説明できる差だけを例外とする（[判定の一致](./verification.ja.md#7-オラクルを変える前に判定の一致を固定する)）。試験を合格させるためだけに、固定したダイジェストを更新してはならない。
- **生成したファイルや記録したファイルを手で編集しない。** 観測、判定、証拠は生成し直す。

## 9. このガイドの限界

- チュートリアルは小さく、合成である。実際のインターフェースには、もっと多くの項目、コード、未解決の問いがある。JSONを書く時間だけでなく、問いに答える時間も計画に入れる。
- チュートリアルのシステムは、パックと同じ仕様から、同じ作者が書いた。ツールの使い方は示せるが、パックが一般に欠陥を捕まえることは示せない。
- 3つの同梱パックは、どれもツールキットの作者が書いた（[同梱パックの作られ方](./bundled-packs.ja.md)）。ほかの人が手助けなしにパックを書いた例は、まだない。それを試みた人の結果は、何が難しかったかも含めて、このツールキットにとって最も役に立つフィードバックになる。
