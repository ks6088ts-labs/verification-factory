# ドメインパックの書き方：初めて書く方へのガイド

[English](./authoring.md) | 日本語

verigateのパックを書いたことがなく、相談できる相手もいない方に向けて、仕様からパックを書き、最初の判定を得るまでの手順を説明します。パックとは、規則をデータとして書いたファイルのことで、verigateはこのファイルを使ってシステムの出力を判定します。読み終えるころには、自分でパックを1つ書き上げ、手書きのケースでは見逃す欠陥を見つけられるようになっています。規則の責任者に承認してもらう前に確認すべき点も分かります。

1〜3節では、パックの役割、内容を決める人、各部分の情報源を説明します。4節は、空のディレクトリから始めて最後まで進められるチュートリアルです。5〜9節は必要になったときに参照する部分で、よくある規則の書き方、エラーメッセージ、レビュー項目、パックの変更方法、このガイドの限界を扱います。

チュートリアルは、記載どおりに実行すれば動作します。ツールキットのテストでは、4節に載せたファイルをすべて保存し、`verigate`コマンドと実行役のスクリプトを記載順にすべて実行しています。`pack.json`の各断片が、組み立て後のファイルと一致することも確認しています。ガイドとコードが食い違うと、ビルドは失敗します。

この前後の作業については、ほかのガイドを参照してください。

| ガイド | 用途 |
| --- | --- |
| このガイド | 仕様に基づいて新しいパックを書き、最初の判定を得る |
| [設定ガイド](./configuration.ja.md) | すべてのキー、検査の種類、関数、コマンドを調べる |
| [検証ガイド](./verification.ja.md) | 完成したパックとそのスイート、AIエージェントが十分かどうかを判断する |
| [同梱パックの作られ方](./bundled-packs.ja.md) | ツールキットに付属する3つのパックの出自を、作例として参照する |

## 1. パックの役割と範囲

パックは、**1つのインターフェースについてレビュー済みの仕様を、データとして書いたもの**です。通常は、電文種別、ファイルレイアウト、APIリソースのいずれか1つについて、特定の1つのバージョンを対象にします。パックに書く内容は次のとおりです。

- 規則：IDを付けた文で書く
- 参照モデル：入力から期待する結果を計算する。結果には、拒否すべきかどうか、拒否する場合のコード、期待するすべての出力値が含まれる
- 検査：システムの出力を参照モデルと比べる。「スキーマ」「情報の欠落」のように名前を付けた層に分ける
- 入力モデル（任意）：入力項目ごとの有効な範囲を書く。verigateはこの範囲から、境界の試験ケースと、AIエージェントが要求できるプローブ（試験の要求）を導出する

一方、次のものはパックの範囲に含まれません。

- コード：パックにPythonは含まれず、何かをimportすることもできません。
- 実装の写し：参照モデルは必ず仕様に基づいて書き、被試験システムから書き起こさないでください。実装を写すとシステムの誤りまで写り込み、誤ったまま両者が一致してしまいます。
- 規則が正しいことの証明：パックにすると、規則をレビューし、実行できるようになります。ただし、規則として正しいかどうかを決めるのは規則の責任者です。
- 試験の実行役：verigateが判定するのは、渡された観測です。観測とは、システムが1つのケースをどう処理したかの記録です。システムを動かして観測を記録する作業は、利用者が行います（4.11節）。

## 2. 始める前に

### 2.1 役割分担

次の役割は1人が複数を兼ねても構いませんが、例外が1つあります。手書きのケースの期待値（*golden*）を、参照モデルを書いた人だけで書かないようにしてください。同じ人が両方を書くと、仕様の読み違いが両方に入り込み、どこでも検出できなくなるからです。

| 役割 | 責任 | 決めること |
| --- | --- | --- |
| 規則の責任者 | インターフェースの意味に責任を持つ（多くの場合、インターフェースの所有者か業務分析の担当者） | 規則の文、拒否コードとその優先順位、仕様上の問いへの回答 |
| パックの作者 | 仕様を`pack.json`に落とし込む | 各規則を検査としてどう表現するか、入力モデル |
| 独立したレビュー担当者、またはgoldenの作者 | 仕様と照らし合わせてパックを読む。必要に応じて、参照モデルを見ずにgoldenの期待値を書く | パックの内容が仕様どおりかどうか |
| 実行役の担当者 | 被試験システムを動かし、観測を記録する | ケースをシステムに渡す方法と、出力を取得する方法 |
| 承認者 | 判断の根拠として証拠を受理する | 準備状況。エージェントとスナップショットの作成者は承認者になれない |

規則の責任者が決まるまで、作業を始めないでください。導出したケースからは、規則の責任者にしか答えられない問いが出てきます（4.13節）。

### 2.2 パックの情報源として使えるもの、使えないもの

期待値は、試験対象のシステムから独立している必要があります。次の表では、独立性を保てる情報源と保てない情報源を分けています。

| 使ってよい | 使ってはならない |
| --- | --- |
| インターフェース仕様：項目の定義、対応付けの規則、検証の規則とエラーコード | 被試験システムのソースコードや出力（期待値の情報源として使う場合） |
| インターフェースの所有者が公開している規範的な出力スキーマ（XSDやJSON Schema） | 本番データ、本物の顧客レコード、本物の電文。入力には合成データを書く |
| コード表と参加者ごとの設定（通貨、状態コード、姓名の順序） | 文として説明できる人がいない規則 |
| 既知の旧システムの制約（桁幅、文字種）。入力モデルの**入力**として使う | 旧システムで観察されたものの、正しいという合意が得られていない挙動 |
| 規則の責任者との間で記録した質問と回答 | LLMが推測した規則。ただし、規則の責任者がほかの草案と同じようにレビューしたものは除く |

旧システムの挙動は、どの境界を試すかを選ぶときには役立ちますが、何が正しいかを決める根拠にはなりません。たとえば、旧システムが氏名を40文字で切り詰めるなら、入力モデルでは40文字と41文字の氏名を試します。新システムが長い氏名を切り詰めるべきか、拒否すべきか、保持すべきかは規則の問題なので、規則の責任者に明文化してもらう必要があります。

### 2.3 パックが適さない場合

起こり得る問題をスキーマと少数の契約テストですでに網羅できているなら、パックは必要ありません。期待する挙動を入力から計算できない場合にも、パックは適していません。どちらの場合も、詳しくは[使うべきでない場面](../README.ja.md#9-使うべきでない場面)を参照してください。

## 3. パックの各部分の情報源

パックを書くときは、次の表を手元に置いてください。パックの部分ごとに、内容の情報源、決める人、使ってはならない情報源をまとめています。

| パックの部分 | 情報源 | 決める人 | 使ってはならない情報源・方法 |
| --- | --- | --- | --- |
| `pack_id`、`version` | 自分たちの命名規則とバージョン管理の規則 | パックの作者 | — |
| `x-sources`（任意の注記） | 各規則の根拠となる仕様の節 | パックの作者 | — |
| `rules` | 仕様。検査できる要求1つにつき1文 | 規則の責任者 | 実装 |
| `layers` | 報告で所見をどう分類したいか | パックの作者 | — |
| `settings` | 仕様にあるコード表と上限、参加者ごとの設定 | 規則の責任者（既定値）、参加者（自分の値） | 参加者の値を式に直接書き込む方法 |
| `output.schema` | 規範となるスキーマ。SHA-256で固定する | インターフェースの所有者 | 実装の出力から生成したスキーマ |
| `expectation.reject_when` | 仕様にある検証規則と、エラーコードの優先順位 | 規則の責任者 | 実装がたまたま採用している確認順序 |
| `derive` | 仕様にある対応付けの規則 | パックの作者。仕様と照らし合わせたレビューを受ける | 実装のコード |
| `stages`と検査 | 規則1つにつき1つ以上の検査 | パックの作者 | — |
| `inputs` | 仕様にある項目の型、長さ、文字種、コードの一覧と、試す価値のある旧システムの上限 | パックの作者 | 本番データ |
| `cases.jsonl`（任意） | 名前を付けて確認したい業務シナリオ | 誰でもよい | — |
| `golden/expectations.json`（任意） | 参照モデルの作者以外が書いた期待結果 | 独立した作者 | 参照モデルや実装 |
| 観測 | 試験の実行役が、被試験システムから記録したもの | 実行役の担当者 | 手作業での編集 |

## 4. チュートリアル：請求データ出力用のパックを書く

旧システムの請求書出力を新しい請求APIへ移行することになり、新システムがすべての請求書を正しく変換できるかを確かめたい、という場面を想定します。

チュートリアルは4つの段階に分かれています。仕様を規則に書き換え（4.1、4.2）、パックを書き（4.3〜4.10）、システムの動作を記録し（4.11、4.12）、最後に判定します（4.13）。引き渡すものは4.14節にまとめています。

以下のファイルは、すべて合成データです。作業は、verigateをインストールした環境の空のディレクトリで行います。インストールには、ツールキットのルートディレクトリで`pip install -e ".[test]"`を実行するか、パッケージを`pip install`してください。以降のパスは、すべてこの空のディレクトリからの相対パスです。

### 4.1 出発点となる仕様

規則の責任者から、次の抜粋を受け取ったとします。実際のプロジェクトでは、バージョンと責任者が明示された文書になるでしょう。規則がどの文に基づくのかをレビュー担当者が正確に確認できるよう、文書名を示し、そのバージョンをパックに記録しておきます。

> **請求API v1 インターフェース仕様（チュートリアル用の抜粋）、第1.0版**
>
> **§1 入力**：旧システムは、請求書ごとに1件のレコードを出力する。項目は、`invoice_no`（"INV"と6桁の数字）、`issued_on`（日付、YYYYMMDD）、`currency`（JPYまたはUSD）、`amount_minor`（通貨の補助単位で表した整数、1〜999,999,999）、`customer_name`（NFKC正規化と前後の空白除去の後で1〜40文字）、`memo`（任意の自由文、正規化後に100文字以内）である。
>
> **§2 出力**：新システムは、請求API v1の請求書を返す。JSON Schema `invoice-v1.schema.json`を規範とする。`invoiceId`、`issuedOn`、`total.amount`、`total.currency`、`customerName`は必須である。
>
> **§3 検証**：レコードは次の順に確認し、最初に該当したエラーのコードを返す。E-ID（請求書番号）、E-DATE（日付）、E-CUR（通貨）、E-AMT（金額）、E-NAME（顧客名が空または長すぎる）、E-CHAR（顧客名またはメモに制御文字がある）、E-MEMO（メモが長すぎる）。
>
> **§4 対応付け**：`invoiceId` = `invoice_no`。`issuedOn` = `issued_on`をYYYY-MM-DD形式にしたもの。`total.amount` = `amount_minor`を通貨の補助単位に基づいて10進数の文字列にしたもので、小数の桁数は通貨の桁数（JPYは0、USDは2）と一致させる。`total.currency` = `currency`。
>
> **§5 テキスト**：`customerName`と`memo`はNFKC正規化し、前後の空白を除去する。それ以外の切り詰めや変更は行わない。出力のテキストに制御文字は含めない。

### 4.2 要求を1つずつ規則の文にする

仕様を段落ごとに読み、1つの出力だけで確認できる要求ごとに規則を1つ書いて、層を割り当てます。

文は、JSONを書き始める**前に**規則の責任者と合意しておきます。完成したパックよりも、文の段階のほうが議論も修正もしやすいからです。文にできない要求はまだ規則になっていないので、規則の責任者に差し戻してください。

上の抜粋からは、次の10の規則ができます。

| 仕様 | 規則ID | 層 | 規則の文 | 確認手段 |
| --- | --- | --- | --- | --- |
| §2 | BIL-SCH-01 | SCHEMA | The invoice validates against the pinned Billing API v1 JSON Schema（請求書が、固定した請求API v1のJSON Schemaに適合する） | 固定したスキーマ |
| §2 | BIL-UR-01 | USAGE | Mandatory fields present: invoiceId, issuedOn, total.amount, total.currency, customerName（必須項目がそろっている） | `present` |
| §4 | BIL-UR-02 | USAGE | total.amount uses exactly the currency's minor-unit decimals（total.amountの小数の桁数が、通貨の補助単位の桁数と一致する） | `decimal_places` |
| §5 | BIL-UR-03 | USAGE | No control characters in any text value（どのテキストにも制御文字が含まれない） | `no_control_chars` |
| §4 | BIL-MAP-01 | MAPPING | invoiceId = invoice_no | `equals` |
| §4 | BIL-MAP-02 | MAPPING | issuedOn is issued_on (YYYYMMDD) rendered as YYYY-MM-DD（issuedOnは、issued_onをYYYY-MM-DD形式にしたものである） | `equals` |
| §4 | BIL-MAP-03 | MAPPING | total is amount_minor as an exact decimal in the currency's minor units, with the same currency（totalは、amount_minorを通貨の補助単位に基づく正確な10進数にしたもので、通貨も一致する） | `decimal_equals` |
| §5 | BIL-LOSS-01 | LOSS | customerName is the NFKC-normalised customer_name, not truncated or altered（customerNameは、customer_nameをNFKC正規化したもので、切り詰めも改変もされていない） | `preserved` |
| §5 | BIL-LOSS-02 | LOSS | memo is the NFKC-normalised memo, not truncated or altered（memoは、入力のmemoをNFKC正規化したもので、切り詰めも改変もされていない） | `preserved` |
| §3 | BIL-V-01 | OUTCOME | The record is accepted, or rejected with the first matching error code: E-ID, E-DATE, E-CUR, E-AMT, E-NAME, E-CHAR, E-MEMO（レコードは受理されるか、最初に該当したエラーコードで拒否される） | `reject_when` |

規則の文はパックのデータであり、所見にもそのまま引用されるため、パックには英語のまま書きます。括弧内は日本語訳です。

層は自由に決められます。ここでは、レビュー担当者が確認する順番に合わせています。

1. 出力の形式は正しいか（SCHEMA）
2. 利用規則に従っているか（USAGE）
3. それぞれの値が正しく対応付けられているか（MAPPING）
4. 失われた情報はないか（LOSS）
5. 受理または拒否の判断は正しいか（OUTCOME）

元のまま残す必要がある自由文の項目は、すべて欠落の規則の対象にしてください。出力がスキーマに適合していても、テキストが失われている場合があるためです。

確認できる要求がすべて表に載り、どの文についても規則の責任者と合意できたら、この手順は完了です。

### 4.3 識別情報と出典

ここからパックを書いていきます。4.3〜4.9節では、同じファイル`invoice_pack/pack.json`の内容を部分ごとに示します。各ブロックは完全なJSONオブジェクトになっているので、最上位のキーを順にファイルへ追加してください。先に全体を見たい場合は、4.10節に完成したファイルがあります。

最初に、パックの識別情報と、各規則を出典に結び付ける注記を書きます。`x-`で始まるキーはローダーでは無視されますが、ファイルとそのSHA-256には含まれるため、規則と一緒にレビューやバージョン管理の対象になります。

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

パックが草案のうちは`0.x`のバージョンを使い、規則の責任者が承認した時点で`1.0.0`に変更します（8節）。

### 4.4 規則と層

4.2節の文を、意味を変えずに書き写します。オラクル（verigateの中で合否を決める部分）が報告する所見には、必ずこのうちのどれかの文が引用されます。宣言していない規則を指定した検査は、ローダーに拒否されます。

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

`severity`はレビュー担当者向けの自由記述で、エンジンは使用しません。

### 4.5 設定とスキーマの固定

コード表の値や参加者によって異なる値は、式を変更せずに差し替えられるよう、`settings`に置きます。この例では、通貨ごとの補助単位の桁数が該当します。式からは`{"param": …}`で設定を読み、判定時には参加者ごとの値を渡すこともできます（[参加者ごとの設定](./configuration.ja.md#6-参加者ごとの設定)）。

次に、規範となるスキーマをパックと同じ場所に保存します。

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

パックに記録するために、このファイルのSHA-256を計算します。

```bash
python3 -c "import hashlib; print(hashlib.sha256(open('invoice_pack/schemas/invoice-v1.schema.json', 'rb').read()).hexdigest())"
```

続いて、設定とダイジェストをパックに書きます。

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

ダイジェストによってスキーマの内容がバイト単位で固定されるため、スキーマが変わったときに見落とすことはありません。上のコマンドでは、このブロックと同じダイジェストが表示されるはずです。改行コードの違いなどで手元のスキーマが1バイトでも異なるとダイジェストも変わり、SCHEMAの層が`Incomplete`になって、どのケースも合格できなくなります。パックには、手元で計算したダイジェストを書いてください。

再配布できないスキーマはコミットせず、`output.schema`に`url`を追加して`verigate fetch-schema`で取得します。

### 4.6 参照モデル：拒否の条件

参照モデルは、入力に関する2つの問いに答えます。1つ目は、その入力を拒否すべきか、拒否するならどのコードを返すべきかという問いです。

`reject_when`には、仕様の§3を同じ順序で書きます。`when`が最初に真になった項目のコードが、期待するコードです。どれも真にならなければ、そのレコードは受理されるものと期待します。`when`に書けるのは[閉じた式言語](./configuration.ja.md#4-式言語)の式で、使える関数はあらかじめ決められたものだけです。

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

次の3点は間違えやすいので注意してください。

- **順序には意味があります**。日付と通貨の両方が不正なレコードについて、期待する結果はE-DATEでの拒否です。仕様では日付を先に確認するからです。
- **`matches`が固定するのは先頭だけです**。末尾も固定するには、パターンの最後に`\Z`を付けます（JSONの中では`\\Z`と書きます）。付け忘れると、余分な桁のある請求書番号も一致してしまいます。
- **任意の入力には既定値が必要です**。§1でメモは任意とされているので、`{"input": "memo", "default": ""}`と書き、メモがない場合は空として扱います。

必須のキーがそろったので、ここで一度`verigate validate invoice_pack`を実行してみてください。`"valid": true`とともに、規則10、検査0と表示されるはずです。

### 4.7 参照モデル：期待する値

2つ目の問いは、出力にどの値が入るべきかです。`derive`に、期待する出力値ごとに名前付きの式を1つずつ、仕様の§4と§5に基づいて書きます。新システムのコードを参考にせず、必ず仕様を読んで書いてください。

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

金額の計算には正確な10進数を使います。式言語に浮動小数点はありません。

### 4.8 検査

検査では、システムの出力を参照モデルと比べます。出力の値は`{"out": "path"}`で、参照モデルの値は`{"ref": …}`で読みます。

検査は段階にまとめ、段階ごとに順に実行します。`"derive": true`を指定した段階では、検査の前に参照モデルが計算されるので、`ref`を使う検査はすべてこのような段階に置いてください。

どの検査にも、対応する規則と層を1つずつ指定します。また、すべての規則に少なくとも1つの検査が必要です。ただし、スキーマの規則は`output.schema`で、受理・拒否の規則は`reject_when`で確認するため、この2つは例外です。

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

欠落を調べる段階（`loss`）では、次の2点が重要です。

- `{"fn": "or", "args": [{"out": "memo"}, ""]}`と書くと、メモがない場合は空として扱われます。そのため、システムは空のメモを省略しても構いませんが、空でないはずのメモがなければ、切り詰めとして報告されます。
- `preserved`の所見には、切り詰めなのか、それ以外の変更なのかが示されます。開発者にとっては、単に「等しくない」と言われるよりも手がかりになります。

もう一度検証すると、今度は検査が8つと表示されるはずです。4.2節の10の規則のうち、上で挙げた2つの例外を除く規則に、検査が1つずつ対応しています。

### 4.9 入力モデル

ここまででパックはケースを判定できるようになりましたが、ケースそのものはまだ人が考えなければなりません。入力モデルを書くと、verigateが境界のケースを導出するため、誰もケースとして思い付かなかった欠陥も見つけられるようになります。

まず、妥当な入力を1つ、`base`として宣言します。次に、§1に書かれている型と上限・下限を項目ごとに指定します。導出したケースとプローブには対応する規則が示されるので、各項目で確かめる規則も挙げておきます。型ごとに生成される境界値は、[入力モデルの説明](./configuration.ja.md#5-入力モデル)を参照してください。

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

`valid`と`invalid`の例は、仕様の境目に当たるものから選びます。うるう日、13月、7桁の日付、大文字でなければならない箇所の小文字などです。`charsets`は、参加者が実際に送ってくる文字に合わせて選んでください。

### 4.10 パックを組み立てて検証する

完成したファイルは次のとおりです。これまでの断片を順にまとめています。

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

パックを検証し、式で使える関数の一覧も表示します。

```bash
verigate validate invoice_pack
verigate functions
```

`validate`の出力に`"valid": true`、パックのID、バージョン、SHA-256、規則10、検査8、層が表示されれば成功です。`"valid": false`の場合は、`error`に修正箇所が示されます（6節）。`functions`では、使用できる演算子と関数をすべて確認できます。

ただし、検証に通ったことで分かるのは、verigateがパックを読み込めるということだけです。内容が仕様どおりかどうかは、次の手順から確かめていきます。

### 4.11 ケースと最初の観測を手で書く

手書きのケースには、名前を付けて確認したいシナリオを1行に1つずつ書きます。`rule_ids`と`intent`は、読む人のための情報です。期待する結果は手書きのケースでも参照モデルから得られるので、ここには書きません。

<!-- file: cases.jsonl -->
```json
{"case_id": "C001", "kind": "convert", "intent": "standard USD invoice", "rule_ids": ["BIL-MAP-01", "BIL-MAP-03"], "input": {"invoice_no": "INV000123", "issued_on": "20261102", "currency": "USD", "amount_minor": 125050, "customer_name": "Seto Ceramics", "memo": "Thank you for your order"}}
{"case_id": "C002", "kind": "convert", "intent": "JPY amount has no decimals", "rule_ids": ["BIL-MAP-03", "BIL-UR-02"], "input": {"invoice_no": "INV000124", "issued_on": "20261102", "currency": "JPY", "amount_minor": 98000, "customer_name": "Seto Ceramics", "memo": ""}}
{"case_id": "C003", "kind": "convert", "intent": "unsupported currency is rejected", "rule_ids": ["BIL-V-01"], "input": {"invoice_no": "INV000125", "issued_on": "20261102", "currency": "EUR", "amount_minor": 4200, "customer_name": "Seto Ceramics", "memo": ""}}
{"case_id": "C004", "kind": "convert", "intent": "full-width kana customer name", "rule_ids": ["BIL-LOSS-01"], "input": {"invoice_no": "INV000126", "issued_on": "20261102", "currency": "JPY", "amount_minor": 5000, "customer_name": "セトセラミックス", "memo": "Delivered to loading bay 2"}}
```

観測は、システムが1つのケースをどう処理したかの記録です。観測のキーが既定のままであれば、`outcomes`の下に手順ごとの項目を1つずつ置き、それぞれに`accepted`、`reject_reason`、`output`を書きます。

`output`には、システムが出力したテキストをそのまま記録してください。判定したいのは実際に送信されるバイト列なので、いったんオブジェクトとして解析し、再度シリアライズしたものは使わないでください。`verigate leaves`（4.13節）でも、テキスト形式の出力が必要です。

形式に慣れるため、最初の1件は手で書いてみます。

<!-- file: first-observation.jsonl -->
```json
{"case_id": "C001", "observation": {"outcomes": [{"accepted": true, "reject_reason": null, "output": "{\"invoiceId\": \"INV000123\", \"issuedOn\": \"2026-11-02\", \"total\": {\"amount\": \"1250.50\", \"currency\": \"USD\"}, \"customerName\": \"Seto Ceramics\", \"memo\": \"Thank you for your order\"}"}]}}
```

この観測を判定します。4件のうち3件はまだ観測がないため、このコマンドは終了コード1で終わるのが正しい動作です。

```bash
verigate judge invoice_pack --cases cases.jsonl --observations first-observation.jsonl  # exit 1: 3件のケースが観測されていない
```

要約が`Passed: 1`と`Incomplete: 3`になり、`not_observed`にC002〜C004が並んでいれば成功です。観測のないケースが合格として扱われることはありません。この仕組みにより、「実行していない」ものが「問題ない」ように見えてしまうのを防いでいます。

### 4.12 システムの観測を記録する

実際のプロジェクトでは、各ケースの入力を被試験システムに送り、その出力を記録する小さなプログラムを、実行役の担当者が用意します。

このチュートリアルでは、仕様に従って動く数行のPythonをシステムに見立てます。ビルドは次の2つです。

- 参照ビルド：正しいと考えているもの
- 候補ビルド：旧システムの60文字幅のメモ欄をそのまま引き継いだもの。これから見つける欠陥はこの部分にある

次の内容を`run_reference.py`として保存します。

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

実行役は、自分で書いた`cases.jsonl`と、verigateが入力モデルから導出する`derived.jsonl`の2つのケースファイルを読み込みます。そのため、先に境界スイートを導出してからスクリプトを実行します。

```bash
verigate derive invoice_pack --out derived.jsonl
python run_reference.py
```

`derive`が35件のケースを報告し、スクリプトが`reference-cases.jsonl`、`reference-derived.jsonl`、`candidate-cases.jsonl`、`candidate-derived.jsonl`の4つのファイルを書き出していれば成功です。

導出したケースの1件目は、基本の入力をそのまま使っています。残りのケースは、いずれも基本の入力の1項目だけを境界値に変えたものです。うるう日、0と1,000,000,000の金額、41文字の氏名、100文字と101文字のメモ、制御文字などが含まれます。期待値は判定時に参照モデルが計算するため、手で書いたものはありません。

### 4.13 判定する：参照ビルド、候補ビルドの順に

候補ビルドより先に、参照ビルドを判定します。正しいはずのビルドが合格しないなら、まずその理由を調べなければなりません。理由が分からないうちは、候補ビルドが不合格になっても、結果を正しく解釈するのが難しいからです。

```bash
verigate judge invoice_pack --cases cases.jsonl --observations reference-cases.jsonl
verigate judge invoice_pack --cases derived.jsonl --observations reference-derived.jsonl
verigate judge invoice_pack --cases cases.jsonl --observations candidate-cases.jsonl
verigate judge invoice_pack --cases derived.jsonl --observations candidate-derived.jsonl --out candidate-verdicts.jsonl  # exit 1: メモ欄の切り詰めが見つかる
```

終了コード1で終わるのは、最後のコマンドだけのはずです。それぞれの実行結果から、次のことが分かります。

| 実行 | 結果 | 分かること |
| --- | --- | --- |
| 手書きのケース、参照ビルド | 4件合格 | 名前を付けたシナリオについて、参照モデルとビルドが一致している |
| 導出したケース、参照ビルド | 35件合格 | 宣言したすべての境界でも一致している。ここで合格しないケースがあれば、**仕様上の問い**として扱う（後述） |
| 手書きのケース、候補ビルド | 4件合格 | 名前を付けたシナリオのメモは60文字より短いため、欠陥が表面化しない |
| 導出したケース、候補ビルド | 33件合格、2件不合格 | 100文字のメモ（ASCIIとアクセント付きラテン文字）が60文字に切り詰められている |

最後の2行を比べてください。同じ欠陥を含むビルドが、手書きのケースにはすべて合格し、導出したケースでは2件が不合格になりました。入力モデルで「メモは100文字まで」と宣言していなければ、この欠陥は表面化しませんでした。

`candidate-verdicts.jsonl`を見ると、不合格になった各ケースについて、違反した規則と具体的な内容を確認できます。

```json
{"rule_id": "BIL-LOSS-02", "layer": "LOSS", "field": "memo", "kind": "truncated", "expected": "len=100", "actual": "len=60"}
```

**正しいと考えているビルドで導出ケースが不合格になっても**、そのケースを削除したり、ビルドに合わせてパックを変えたりしてはいけません。ビルドに欠陥があるか、あるいは仕様がその境目（41文字の氏名の扱いなど）について何も定めていないかのどちらかなので、規則の責任者に確認してください。得られた回答は、多くの場合、次のバージョンのパックに新しい規則または拒否コードとして反映されます。

最後に、すべての出力値がいずれかの規則で制約されていることを確かめます。

```bash
verigate leaves invoice_pack --cases cases.jsonl --observations reference-cases.jsonl --case-id C001
```

このコマンドは、受理された出力1件のリーフ（末端の値）を順に1つずつ変え、変えても合格してしまうリーフを報告します。リーフが6つあり、6つとも制約されていて、`unconstrained`の一覧が空であれば成功です。自分のパックで制約されていないリーフが見つかった場合は、正当な理由がある（生成時刻など）か、規則が不足しているかのどちらかです。

### 4.14 引き渡すもの

次のものがそろえば、草案をレビューに出せます。

1. `invoice_pack/`（パックとスキーマ）。`verigate validate`で表示される`pack_id`、`version`、SHA-256を添える
2. 仕様の該当箇所を示した4.2節の規則の表。パックの`x-sources`にも同じ対応関係が入っている
3. 4.13節の結果と、未解決の仕様上の問いの一覧
4. 判定に使った参加者の設定（パックの既定値と異なるものがある場合）

この後は、[検証ガイド](./verification.ja.md)に進んでください。変異（正しいコードに意図的に加えた小さな変更）を使ってオラクルを測定する方法、判定の一致を固定する方法、AIエージェントを導出スイートの基準線と比べる方法、証拠を人に引き渡す方法を説明しています。

## 5. よくある規則の書き方

チュートリアルで扱わなかった要求が仕様に出てきたときは、次の表を参照してください。どのパターンも同梱パックで使っているので、前後の文脈は実際のパックで確認できます。

| 仕様にある要求 | パターン | 例 |
| --- | --- | --- |
| コードを表で変換する | 表を`settings`に置き、`{"fn": "lookup", "args": [{"input": "status_code"}, {"param": "status_map"}]}`で読む。未知のコードは先に`not_in`で拒否する | [api_v2](../packs/api_v2/pack.json)の`Status` |
| 金額を補助単位で表す | `derive`で`decimal_minor`、検査で`decimal_equals`と`decimal_places`を使う | api_v2の`Balance`、[orders_edi](../packs/orders_edi/pack.json)の`Total` |
| 繰り返しのある明細行を合計する | `{"fn": "sum", "args": [{"map": {"over": {"input": "lines"}, "do": {"fn": "mul", "args": [{"item": "qty"}, {"item": "unit_price_minor"}]}}}]}` | orders_ediの`Total` |
| 値の書式を変える（日付、郵便番号） | `iso_date_from_yyyymmdd`を使う。または`slice`と`join`を組み合わせる | api_v2の`OpenedOn`、orders_ediの`PostalCode` |
| 自由文を失わない | すべての自由文の項目に`preserved`を使う。あふれる可能性があれば`stuffing`も追加する（下記） | [payments_iso20022](../packs/payments_iso20022/pack.json)の`MAP-RMT-01` |
| 検証の順序でエラーコードが決まる | 仕様の順に`reject_when`を書く | すべての同梱パック |
| 入力が任意である | `{"input": "memo", "default": ""}`と書く | このチュートリアル |
| 値が参加者によって異なる（姓名の順序、通貨） | `settings`のキーにして`param`で読む。`--settings`を付けて判定し、その値を証拠とともに記録する | api_v2の`name_order` |
| 値の一覧を順序どおりに保つ | 入力項目の型を`list`にする（要素には`name[]`を使う）。`preserved`は一覧を要素ごとに比べ、`max_count`は件数を制限する | api_v2の`tags` |
| 再送で2件目のレコードを作らない | `expectation.idempotency`と`replay`を書く | orders_edi |
| XMLを出力する | `output.format: "xml"`と`namespace`を指定し、長いパスには`aliases`を使う | payments_iso20022 |
| 旧来の固定長やコードページの形式を扱う | 実行役の中で旧来のレコードをJSONに変換し、桁幅と文字種を入力モデルに宣言する。パックは、変換後の入力と新しい出力を判定する | orders_edi（固定長の「ORD-1」） |

このうち、次の2つについて補足します。

- **未知のコードを先に拒否する理由**：既定値を指定していない`lookup`は、未知のキーをオラクルの`Error`にします。合格になることはありませんが、「拒否されるはず」という期待は`reject_when`で表す必要があるため、未知のコードを先に拒否します。
- **あふれたテキストの扱い**：長いテキストの続きを別の要素に入れることが、仕様で認められている場合があります。このときは、要素を連結してから比べます。`stuffing`を追加しておくと、無関係な要素に押し込まれたテキストも検出できます。

規則に必要な論理をあらかじめ決められた関数で表せないときに、誰もレビューできないような長い式をつないで回避するのは避けてください。コアへの関数の追加を依頼し、テストを付けてレビューを受けた変更として取り込みます。パックにコードを書くことはありません。

## 6. ローダーのエラーの意味と対処

ローダーは、ファイル全体を検証し、最初に見つけた問題で停止します。問題の場所はメッセージに示されます。ほかの問題が残っている可能性もあるので、修正するたびに`verigate validate`を実行し直してください。

| メッセージ（例） | 原因 | 対処 |
| --- | --- | --- |
| `unknown top-level keys ['stage']` | キーの綴りの誤り | [設定ガイド](./configuration.ja.md#2-packjsonのキー)にあるキー名を使う。注記のキーは`x-`で始める |
| `stages[0].checks[1]: unknown keys ['place']` | 検査のキーの綴りの誤り。検査では`x-`のキーを使えない | [検査の種類](./configuration.ja.md#3-検査の種類)で必須と任意のキーを確認する |
| `stages[0].checks[0]: undeclared rule 'BIL-UR-9'` | 検査に指定した規則が`rules`にない | 先に規則を宣言するか、IDを修正する |
| `rule BIL-UR-01: undeclared layer 'USE'` | 層が`layers`にない | `layers`に追加するか、名前を修正する |
| `derive.Amount: unknown function 'decimalminor'` | 登録されていない関数を使っている | `verigate functions`で関数名を確認する |
| `inputs.fields.memo: missing ['max_len']` | 項目の型に必須のキーがない | [入力モデル](./configuration.ja.md#5-入力モデル)を確認する |
| `expectation cites an undeclared layer or rule` | `expectation.layer`または`rule_id`が宣言されていない | 両方を宣言する |

判定して初めて分かる問題もあります。次の問題は、ローダーのエラーではなく、判定結果として報告されます。

- スキーマが欠落または改変されていると、スキーマの層が`Incomplete`になります。
- `default`を指定していない入力パスに値がない場合や、`lookup`に未知のキーが渡された場合は、その層が`Error`になり、ケースは`Incomplete`になります。

いずれの場合も、ケースが合格になることはありません。

## 7. 規則の責任者が承認する前のレビュー項目

- [ ] すべての規則の文について、根拠となる仕様の節をたどれる（`x-sources`）。規則の責任者がすべての文を読んでいる。
- [ ] スキーマと受理・拒否の規則を除くすべての規則に、少なくとも1つの検査がある。どの検査にも、確認対象の規則が示されている。
- [ ] `reject_when`のコードが、仕様の優先順位どおりに並んでいる。
- [ ] `derive`の式を、すべて仕様に基づいて書いている。作者以外の人が、仕様と照らし合わせて読んでいる。
- [ ] 自由文の出力項目のすべてに、`preserved`の検査がある。
- [ ] スキーマをダイジェストで固定しており、基本の入力を判定するとスキーマの層に合格する。
- [ ] 仕様で制約されているすべての入力項目を、上限・下限と文字種も含めて入力モデルに記述している。
- [ ] 導出したケースが、参照ビルドですべて合格する。合格しないものは、欠陥または仕様上の問いとして、担当者とともに記録している。
- [ ] `verigate leaves`の報告に、正当な理由のない制約漏れのリーフがない。
- [ ] 既定値と異なる参加者の設定を、パックのバージョンと並べて記録している。

## 8. パックを後から変更する

どの規則に基づく判定なのかが分からなければ、判定結果は解釈できません。そのため、パックを変更するときは必ず、識別情報、レビュー、新しい証拠の3つが必要です。

- **すべての証拠に、パックの識別情報を記録します**。`pack_id`、`version`、SHA-256の3つをすべて含めてください。
- **規則の文、`reject_when`、`derive`、検査、設定の既定値を変えた場合は、すべて規則の変更として扱います**。新しいバージョンと新しい証拠を用意し、差分について規則の責任者のレビューを受けてください。
- **入力モデルの変更も記録します**。項目や値を追加すると、導出されるケースが変わるためです。
- **承認済みのパックは、変更する前に判定を固定します**。幅広いケースを使い、新しいバージョンでも同じ判定が再現されることを条件にします。許容する差は、意図した規則の変更で説明できるものだけです（[判定の一致](./verification.ja.md#7-オラクルを変える前に現在の判定を固定する)）。テストを合格させるためだけに、固定したダイジェストを更新してはいけません。
- **生成または記録したファイルを、手作業で編集しないでください**。観測、判定、証拠は生成し直します。

## 9. このガイドの限界

- チュートリアルは小規模で、合成データを使っています。実際のインターフェースには、より多くの項目、コード、未解決の問いがあるため、JSONを書く時間だけでなく、問いを解決する時間も見込んで計画してください。
- チュートリアルのシステムは、パックと同じ仕様に基づいて、同じ作者が書いたものです。ツールの使い方を示すことはできますが、パックが欠陥を検出できると一般的に示すものではありません。
- 3つの同梱パックは、すべてツールキットの作者が書きました（[同梱パックの作られ方](./bundled-packs.ja.md)）。ほかの人が手助けなしにパックを書いた例は、まだありません。実際に試した方の結果は、難しかった点も含めて、このツールキットにとって最も有益なフィードバックになります。
