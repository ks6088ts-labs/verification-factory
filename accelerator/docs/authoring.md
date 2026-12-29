# Writing a domain pack: a guide for new authors

English | [日本語](./authoring.ja.md)

This guide is for someone who has never written a verigate pack and has no one to ask. A pack is a file of rules, written as data, that verigate uses to judge what a system produced. By the end of this guide you will have written one and used it to find a defect that hand-written cases miss. You will also know what to check before a rule owner approves it.

Sections 1 to 3 explain what a pack is, who decides what goes into it and where each part comes from. Section 4 is a complete tutorial that starts from an empty directory. Sections 5 to 9 are for later use: common patterns, error messages, a review checklist, how to change a pack, and the limits of this guide.

The tutorial runs as written. The toolkit's tests save every file shown in section 4, then run every `verigate` command and the runner script in the order given. They also check each `pack.json` fragment against the assembled file. If the guide and the code disagree, the build fails.

The other guides cover what comes before and after:

| Guide | Use it for |
| --- | --- |
| This guide | writing a new pack, from a specification to a first verdict |
| [Configuration guide](./configuration.md) | the reference for every key, check type, function and command |
| [Verification guide](./verification.md) | deciding whether a finished pack, its suites and an AI agent are adequate |
| [How the bundled packs were made](./bundled-packs.md) | the origin of the three packs that ship with the toolkit, as worked examples |

## 1. What a pack is, and what it is not

A pack is the **reviewed specification of one interface, written as data**. It usually covers one version of one message type, one file layout or one API resource. It holds:

- the rules, written as sentences with IDs;
- a reference model, which reads an input and computes the expected result: whether the input should be rejected (and with which code) and every expected output value;
- the checks, which compare the output your system produced with the reference model. Checks are grouped into named layers, such as "schema" or "lost information";
- optionally, an input model, which describes the valid range of each input field. verigate uses it to derive test cases at the boundaries, and the probes (test requests) that an AI agent may make.

Do not expect the following from a pack:

- **Code.** Packs contain no Python and cannot import anything.
- **A copy of the implementation.** You write the reference model from the specification, never from the system under test. A copy would repeat the system's mistakes and agree with them.
- **Proof that the rules are right.** A pack makes the rules reviewable and executable. Whether they are the right rules is the rule owner's decision.
- **A test runner.** verigate judges the observations you give it. An observation is a record of what your system did with one case. Running the system and recording observations is your job (section 4.11).

## 2. Before you start

### 2.1 Roles

One person may hold several of the roles below, with one exception. The person who writes the reference model should not be the only one who writes the expected values for hand cases (the *golden* expectations). If one person writes both, a misreading of the specification goes into both, and nothing detects it.

| Role | Responsibility | Decides |
| --- | --- | --- |
| Rule owner | owns the meaning of the interface (often the interface owner or a business analyst) | rule text, rejection codes and their priority, and answers to specification questions |
| Pack author | turns the specification into `pack.json` | how each rule is expressed as checks, and the input model |
| Independent reviewer or golden author | reads the pack against the specification; optionally writes golden expectations without looking at the reference model | whether the pack says what the specification says |
| Runner owner | runs the system under test and records observations | how cases reach the system and how outputs are captured |
| Approver | accepts the evidence for a decision | readiness. An agent cannot be the approver, and neither can the snapshot's creator |

Do not start without a named rule owner. Derived cases will raise questions that only the rule owner can answer (section 4.13).

### 2.2 What you may write a pack from, and what you may not

Expected values must stay independent of the system you are testing. The table separates the sources that keep them independent from the ones that do not.

| Use | Do not use |
| --- | --- |
| The interface specification: field definitions, mapping rules, validation rules and error codes | The source code or the outputs of the system under test, as the source of expected values |
| The normative output schema (XSD or JSON Schema) published by the interface owner | Production data, real customer records or real messages. Write synthetic inputs |
| Code tables and per-participant configuration (currencies, status codes, name order) | Rules that nobody can state as a sentence |
| Known legacy constraints (column widths, character sets) as **inputs** to the input model | Behaviour you observed in the old system but nobody agreed was correct |
| Questions and answers recorded with the rule owner | An LLM's guess at the rules, unless the rule owner reviews it like any other draft |

Legacy behaviour is useful for choosing which boundaries to test, but not for deciding what is correct. Suppose the old system truncates names at 40 characters. The input model should then test names of 40 and 41 characters. Whether the new system must truncate, reject or preserve the longer name is a rule, and the rule owner has to state it.

### 2.3 When not to write a pack

A pack is unnecessary if a schema and a few contract tests already cover what can go wrong. It also does not fit if expected behaviour cannot be computed from the input. See [when not to use it](../README.md#9-when-not-to-use-it) for both cases.

## 3. Where each part of a pack comes from

Use this table while you write. For each part it says where the content comes from, who decides it, and which source you must not use.

| Part of the pack | Comes from | Decided by | Never from |
| --- | --- | --- | --- |
| `pack_id`, `version` | your naming and versioning convention | pack author | — |
| `x-sources` (optional annotation) | citations of the specification sections behind each rule | pack author | — |
| `rules` | the specification, one sentence per checkable requirement | rule owner | the implementation |
| `layers` | how you want findings grouped in reports | pack author | — |
| `settings` | code tables and limits in the specification; per-participant configuration | rule owner (defaults), participants (their values) | hard-coding a participant's value into an expression |
| `output.schema` | the normative schema, pinned by SHA-256 | interface owner | a schema generated from the implementation's output |
| `expectation.reject_when` | the specification's validation rules and the priority order of error codes | rule owner | the order in which the implementation happens to check |
| `derive` | the specification's mapping rules | pack author, reviewed against the specification | the implementation's code |
| `stages` and checks | one or more checks per rule | pack author | — |
| `inputs` | field types, lengths, character sets and code lists in the specification, plus legacy limits worth testing | pack author | production data |
| `cases.jsonl` (optional) | business scenarios that someone wants to see by name | anyone | — |
| `golden/expectations.json` (optional) | expected outcomes written by someone other than the reference model's author | independent author | the reference model or the implementation |
| observations | your test runner, from the system under test | runner owner | hand editing |

## 4. Tutorial: a pack for a billing export

You are migrating a legacy invoice export to a new Billing API, and you want to know whether the new system converts every invoice correctly.

The tutorial has four stages. You turn the specification into rules (4.1 and 4.2), write the pack (4.3 to 4.10), record what the system does (4.11 and 4.12), and judge it (4.13). Section 4.14 lists what to hand over.

Every file below is synthetic. Work in an empty directory with verigate installed: run `pip install -e ".[test]"` from the toolkit's root directory, or `pip install` the package. All paths are relative to your empty directory.

### 4.1 The specification you start from

The rule owner gives you this excerpt. In a real project it would be a document with a version and an owner. Cite it, and record its version in the pack, so that a reviewer knows exactly which text the rules came from.

> **Billing API v1 interface specification (tutorial excerpt), version 1.0**
>
> §1 **Input.** The legacy export writes one record per invoice: `invoice_no` ("INV" and six digits), `issued_on` (date, YYYYMMDD), `currency` (JPY or USD), `amount_minor` (an integer number of minor currency units, 1 to 999,999,999), `customer_name` (1 to 40 characters after NFKC normalisation and trimming) and `memo` (optional free text, at most 100 characters after normalisation).
>
> §2 **Output.** The new system returns a Billing API v1 invoice. The JSON Schema `invoice-v1.schema.json` is normative. `invoiceId`, `issuedOn`, `total.amount`, `total.currency` and `customerName` are mandatory.
>
> §3 **Validation.** Records are checked in this order, and the first failure's code is returned: E-ID (invoice number), E-DATE (date), E-CUR (currency), E-AMT (amount), E-NAME (customer name empty or too long), E-CHAR (control character in the name or the memo), E-MEMO (memo too long).
>
> §4 **Mapping.** `invoiceId` = `invoice_no`. `issuedOn` = `issued_on` as YYYY-MM-DD. `total.amount` = `amount_minor` in the currency's minor units, as a decimal string with exactly the currency's decimals (JPY 0, USD 2). `total.currency` = `currency`.
>
> §5 **Text.** `customerName` and `memo` are NFKC-normalised and trimmed. They are never truncated or altered otherwise. No output text contains a control character.

### 4.2 Turn each requirement into a rule sentence

Go through the specification paragraph by paragraph. Write one rule for each requirement that you can check on one output, and assign it a layer.

Agree the sentences with the rule owner **before** you write any JSON, because a sentence is easier to discuss and correct than a finished pack. If you cannot write a requirement as a sentence, it is not a rule yet: take it back to the rule owner.

For the excerpt above, the result is ten rules:

| Specification | Rule ID | Layer | Rule sentence | Checked by |
| --- | --- | --- | --- | --- |
| §2 | BIL-SCH-01 | SCHEMA | The invoice validates against the pinned Billing API v1 JSON Schema | the pinned schema |
| §2 | BIL-UR-01 | USAGE | Mandatory fields present: invoiceId, issuedOn, total.amount, total.currency, customerName | `present` |
| §4 | BIL-UR-02 | USAGE | total.amount uses exactly the currency's minor-unit decimals | `decimal_places` |
| §5 | BIL-UR-03 | USAGE | No control characters in any text value | `no_control_chars` |
| §4 | BIL-MAP-01 | MAPPING | invoiceId = invoice_no | `equals` |
| §4 | BIL-MAP-02 | MAPPING | issuedOn is issued_on (YYYYMMDD) rendered as YYYY-MM-DD | `equals` |
| §4 | BIL-MAP-03 | MAPPING | total is amount_minor as an exact decimal in the currency's minor units, with the same currency | `decimal_equals` |
| §5 | BIL-LOSS-01 | LOSS | customerName is the NFKC-normalised customer_name, not truncated or altered | `preserved` |
| §5 | BIL-LOSS-02 | LOSS | memo is the NFKC-normalised memo, not truncated or altered | `preserved` |
| §3 | BIL-V-01 | OUTCOME | The record is accepted, or rejected with the first matching error code: E-ID, E-DATE, E-CUR, E-AMT, E-NAME, E-CHAR, E-MEMO | `reject_when` |

You choose the layers. Here they follow the questions a reviewer asks, in this order:

1. Is the output well-formed (SCHEMA)?
2. Does it follow the usage rules (USAGE)?
3. Does each value map correctly (MAPPING)?
4. Was anything lost (LOSS)?
5. Was the decision to accept or reject right (OUTCOME)?

Put every free-text field that must survive intact under a loss rule. An output can satisfy the schema and still have lost text.

**You are done when** every requirement you can check has a row and the rule owner has agreed every sentence.

### 4.3 Identity and sources

Now write the pack. Sections 4.3 to 4.9 each show one or more parts of the same file, `invoice_pack/pack.json`. Every block is a complete JSON object: merge its top-level keys into the file as you go. If you prefer to read first, section 4.10 has the complete file.

Start with the identity of the pack and an annotation that ties each rule to its source. The loader ignores keys that start with `x-`. They are still part of the file and of its SHA-256, so they are reviewed and versioned together with the rules.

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

Use a `0.x` version while the pack is a draft. Change it to `1.0.0` when the rule owner approves the pack (section 8).

### 4.4 Rules and layers

Copy the sentences from section 4.2 without changing their meaning. The oracle, which is the part of verigate that decides pass or fail, cites one of these sentences in every finding it reports. The loader rejects a check that cites a rule you did not declare.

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

`severity` is free text for reviewers. The engine does not use it.

### 4.5 Settings and the pinned schema

Some values come from a code table or differ between participants. Put them in `settings`, so that they can change without a change to the expressions. Here that is the number of minor-unit decimals for each currency. Expressions read a setting with `{"param": …}`, and each participant can pass its own values when judging ([per-participant settings](./configuration.md#6-per-participant-settings)).

Next, save the normative schema next to the pack:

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

Compute its SHA-256, which the pack will record:

```bash
python3 -c "import hashlib; print(hashlib.sha256(open('invoice_pack/schemas/invoice-v1.schema.json', 'rb').read()).hexdigest())"
```

Then write the settings and the digest into the pack:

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

The digest pins the exact bytes of the schema, so a changed schema cannot go unnoticed. The command should print the same digest as the block above. If your copy differs by one byte, for example in line endings, the digest is different, the SCHEMA layer becomes `Incomplete` and no case can pass. Put the digest you computed into the pack.

If the schema may not be redistributed, do not commit it. Add a `url` to `output.schema` and fetch the file with `verigate fetch-schema`.

### 4.6 The reference model: rejections

The reference model answers two questions about an input. The first is whether it should be rejected, and with which code.

`reject_when` is §3 of the specification, in the same order. The first entry whose `when` is true gives the expected code. If none is true, the record is expected to be accepted. Each `when` is an expression in the [closed expression language](./configuration.md#4-expression-language), which offers a fixed set of functions and nothing else.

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

Three details are easy to get wrong:

- **Order matters.** A record with both a bad date and a bad currency is expected to fail with E-DATE, because the specification checks the date first.
- **`matches` is anchored only at the start.** To anchor the end too, finish the pattern with `\Z`, written `\\Z` inside JSON. Without it, an invoice number with extra digits would match.
- **An optional input needs a default.** `{"input": "memo", "default": ""}` treats a missing memo as empty, because §1 says the memo is optional.

**To check your work so far,** run `verigate validate invoice_pack`. The file now has every required key, so you should see `"valid": true` with 10 rules and 0 checks.

### 4.7 The reference model: expected values

The second question is which values the output should contain. `derive` holds one named expression for every expected output value, taken from §4 and §5 of the specification. Write each expression by reading the specification, not the new system's code.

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

Amounts use exact decimals. The expression language has no floating point.

### 4.8 Checks

The checks compare what your system produced with the reference model. A check reads the produced output with `{"out": "path"}` and the reference model with `{"ref": …}`.

Checks are grouped into stages, which run in order. A stage with `"derive": true` computes the reference model before its checks, so put every check that uses `ref` in such a stage.

Every check cites one rule and one layer. Write at least one check for every rule, with two exceptions: `output.schema` covers the schema rule, and `reject_when` covers the outcome rule.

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

Two details in the loss stage matter:

- `{"fn": "or", "args": [{"out": "memo"}, ""]}` treats a missing memo as empty. The system may therefore omit an empty memo, but if a non-empty memo is missing, it is reported as truncated.
- `preserved` says in its finding whether the text was truncated or changed in some other way. That tells a developer more than "not equal".

**To check your work,** validate again. You should now see 8 checks: one for each of the ten rules in section 4.2 except the two exceptions above.

### 4.9 Input model

So far the pack can judge a case, but someone still has to think of the case. The input model lets verigate derive cases at the boundaries, and so find defects that nobody wrote a case for.

Declare one valid input as `base`. Then give each field the type and limits stated in §1. For each field, also list the rules it exercises, because derived cases and probes cite them. The [input model reference](./configuration.md#5-input-model) lists the boundary values generated for each type.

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

Choose the `valid` and `invalid` examples from the specification's edge cases: a leap day, a month 13, a seven-digit date, lower case where upper case is required. Choose `charsets` from the characters your participants actually send.

### 4.10 Assemble and validate the pack

This is the complete file: the fragments above, merged in order.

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

Validate it, and list the functions that expressions may use:

```bash
verigate validate invoice_pack
verigate functions
```

**It worked if** `validate` prints `"valid": true`, the pack's ID, version and SHA-256, 10 rules, 8 checks and the layers. If it prints `"valid": false`, the `error` names the place to fix (section 6). `functions` lists every operator and function you may use.

A valid pack is one that verigate can load. Whether it says what the specification says is still open, and the next steps test that.

### 4.11 Hand cases, and a first observation written by hand

Hand cases are the scenarios that someone wants to see by name. Each line is one case. `rule_ids` and `intent` are for readers. You do not write the expected outcome here: it still comes from the reference model.

<!-- file: cases.jsonl -->
```json
{"case_id": "C001", "kind": "convert", "intent": "standard USD invoice", "rule_ids": ["BIL-MAP-01", "BIL-MAP-03"], "input": {"invoice_no": "INV000123", "issued_on": "20261102", "currency": "USD", "amount_minor": 125050, "customer_name": "Seto Ceramics", "memo": "Thank you for your order"}}
{"case_id": "C002", "kind": "convert", "intent": "JPY amount has no decimals", "rule_ids": ["BIL-MAP-03", "BIL-UR-02"], "input": {"invoice_no": "INV000124", "issued_on": "20261102", "currency": "JPY", "amount_minor": 98000, "customer_name": "Seto Ceramics", "memo": ""}}
{"case_id": "C003", "kind": "convert", "intent": "unsupported currency is rejected", "rule_ids": ["BIL-V-01"], "input": {"invoice_no": "INV000125", "issued_on": "20261102", "currency": "EUR", "amount_minor": 4200, "customer_name": "Seto Ceramics", "memo": ""}}
{"case_id": "C004", "kind": "convert", "intent": "full-width kana customer name", "rule_ids": ["BIL-LOSS-01"], "input": {"invoice_no": "INV000126", "issued_on": "20261102", "currency": "JPY", "amount_minor": 5000, "customer_name": "セトセラミックス", "memo": "Delivered to loading bay 2"}}
```

An observation is what your system did with one case. With the default observation keys, it has one entry under `outcomes` for each step, with `accepted`, `reject_reason` and `output`.

Record `output` as the text your system produced, not as an object that you parsed and serialised again. You want to judge the bytes that would be sent, and `verigate leaves` (section 4.13) needs text.

Write the first observation by hand to see the format:

<!-- file: first-observation.jsonl -->
```json
{"case_id": "C001", "observation": {"outcomes": [{"accepted": true, "reject_reason": null, "output": "{\"invoiceId\": \"INV000123\", \"issuedOn\": \"2026-11-02\", \"total\": {\"amount\": \"1250.50\", \"currency\": \"USD\"}, \"customerName\": \"Seto Ceramics\", \"memo\": \"Thank you for your order\"}"}]}}
```

Now judge it. Three of the four cases have no observation yet, so this command is expected to end with exit code 1:

```bash
verigate judge invoice_pack --cases cases.jsonl --observations first-observation.jsonl  # exit 1: three cases not observed
```

**It worked if** the summary is `Passed: 1` and `Incomplete: 3`, and `not_observed` lists C002 to C004. A case with no observation is never treated as passed. This is how verigate keeps "not run" from looking like "fine".

### 4.12 Record observations from your system

In a real project, the runner owner writes a small program. It sends each case's input to the system under test and records what the system produced.

Here the system is a few lines of Python that follow the specification. It has two builds:

- the reference build, which you believe is correct;
- the candidate build, which copies a legacy memo column 60 characters wide. This is the defect you are going to find.

Save the following as `run_reference.py`:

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

The runner reads two files of cases: `cases.jsonl`, which you wrote, and `derived.jsonl`, which verigate derives from the input model. So derive that boundary suite first, then run the script:

```bash
verigate derive invoice_pack --out derived.jsonl
python run_reference.py
```

**It worked if** `derive` reports 35 cases and the script has written four files: `reference-cases.jsonl`, `reference-derived.jsonl`, `candidate-cases.jsonl` and `candidate-derived.jsonl`.

The first derived case is the base input itself. Each of the others changes a single field of the base input to a boundary value: the leap day, an amount of 0 and of 1,000,000,000, a 41-character name, a 100-character and a 101-character memo, a control character, and so on. None of them has a hand-written expectation. The reference model gives it when judging.

### 4.13 Judge: reference build first, then the candidate

Judge the reference build before the candidate. If the build you believe is correct does not pass, you first have to find out why; until then a failure of the candidate is hard to interpret.

```bash
verigate judge invoice_pack --cases cases.jsonl --observations reference-cases.jsonl
verigate judge invoice_pack --cases derived.jsonl --observations reference-derived.jsonl
verigate judge invoice_pack --cases cases.jsonl --observations candidate-cases.jsonl
verigate judge invoice_pack --cases derived.jsonl --observations candidate-derived.jsonl --out candidate-verdicts.jsonl  # exit 1: the memo column is found
```

Only the last command should end with exit code 1. This is what each run tells you:

| Run | Result | What it tells you |
| --- | --- | --- |
| Hand cases, reference build | 4 passed | the reference model and the build agree on the named scenarios |
| Derived cases, reference build | 35 passed | they also agree at every declared boundary. A case that does not pass here is a **specification question** (below) |
| Hand cases, candidate build | 4 passed | the named scenarios have memos shorter than 60 characters, so they cannot see the defect |
| Derived cases, candidate build | 33 passed, 2 failed | the 100-character memos (ASCII and accented Latin) are cut to 60 |

Compare the last two rows. The same defective build passed every hand case and failed two derived ones. The defect became visible only because the input model declares that a memo may have 100 characters.

Each failed case in `candidate-verdicts.jsonl` cites the rule and says what happened:

```json
{"rule_id": "BIL-LOSS-02", "layer": "LOSS", "field": "memo", "kind": "truncated", "expected": "len=100", "actual": "len=60"}
```

**If a derived case fails on the build you believe is correct,** do not delete the case or change the pack to fit the build. Either the build has a defect, or the specification says nothing about that edge (for example, what happens to a 41-character name). Take the case to the rule owner. The answer usually becomes a new rule or a new rejection code in the next pack version.

Finally, check that every output value is constrained by some rule:

```bash
verigate leaves invoice_pack --cases cases.jsonl --observations reference-cases.jsonl --case-id C001
```

The command changes each leaf (each single value) of one accepted output in turn and reports the leaves whose change still passes. **It worked if** it reports 6 leaves, all 6 constrained, and an empty `unconstrained` list. In your own pack, an unconstrained leaf is either justified (a generated timestamp, for example) or a sign that a rule is missing.

### 4.14 What to hand over

Your draft is ready for review when you can hand over:

1. `invoice_pack/` (the pack and its schema), with its `pack_id`, `version` and SHA-256 from `verigate validate`;
2. the rule table from section 4.2 with its specification citations, which `x-sources` repeats inside the pack;
3. the results of section 4.13 and the list of open specification questions;
4. the participant settings you judged with, if any differ from the pack's defaults.

From here, continue with the [verification guide](./verification.md). It covers measuring the oracle with mutants (small deliberate changes to correct code), freezing verdict parity, comparing an AI agent with the derived baseline, and handing evidence to humans.

## 5. Patterns for common rules

Look here when your specification contains something the tutorial did not. Every pattern below appears in a bundled pack; open the pack to see it in context.

| Requirement in the specification | Pattern | Example |
| --- | --- | --- |
| A code is translated through a table | Put the table in `settings` and read it with `{"fn": "lookup", "args": [{"input": "status_code"}, {"param": "status_map"}]}`. Reject unknown codes first with `not_in` | [api_v2](../packs/api_v2/pack.json) `Status` |
| An amount in minor units | `decimal_minor` in `derive`, `decimal_equals` and `decimal_places` in checks | `Balance` in api_v2, `Total` in [orders_edi](../packs/orders_edi/pack.json) |
| A total over repeated lines | `{"fn": "sum", "args": [{"map": {"over": {"input": "lines"}, "do": {"fn": "mul", "args": [{"item": "qty"}, {"item": "unit_price_minor"}]}}}]}` | `Total` in orders_edi |
| A reformatted value (date, postal code) | `iso_date_from_yyyymmdd`; `join` with `slice` | `OpenedOn` in api_v2, `PostalCode` in orders_edi |
| Free text must not be lost | `preserved` on every free-text field, with `stuffing` if text may overflow (see below) | `MAP-RMT-01` in [payments_iso20022](../packs/payments_iso20022/pack.json) |
| Validation order decides the error code | `reject_when` in the specification's order | every bundled pack |
| An optional input | `{"input": "memo", "default": ""}` | this tutorial |
| A participant-specific value (name order, currencies) | A key in `settings`, read with `param`. Judge with `--settings` and record the value with the evidence | `name_order` in api_v2 |
| A list of values must be kept, in order | Input field type `list` (and `name[]` for its items). `preserved` compares lists element by element; `max_count` limits them | `tags` in api_v2 |
| A resend must not create a second record | `expectation.idempotency` and the `replay` section | orders_edi |
| XML output | `output.format: "xml"`, `namespace`, and `aliases` for long paths | payments_iso20022 |
| A legacy fixed-width or code-page format | Parse the legacy record into JSON in your runner, and declare its widths and character sets in the input model. The pack judges the parsed input and the new output | orders_edi (fixed-width "ORD-1") |

Two of these patterns need more explanation.

- **Unknown codes.** Without a default, `lookup` turns an unknown key into an oracle `Error`, never a pass. The expected rejection has to come from `reject_when`, which is why the pattern rejects unknown codes first.
- **Overflowing text.** A specification may allow long text to continue in another element. In that case, compare the joined elements. Add `stuffing` to detect text that was pushed into an unrelated element.

If a rule needs logic that the fixed functions cannot express, do not work around it with a long chain of expressions that nobody can review. Ask for a function to be added to the core, as a reviewed change with tests. Packs never contain code.

## 6. Loader errors and what they mean

The loader checks the whole file and stops at the first problem. The message names the place. After each fix, run `verigate validate` again, because there may be another problem behind the first.

| Message (example) | Cause | Fix |
| --- | --- | --- |
| `unknown top-level keys ['stage']` | a misspelt key | use the key names in the [configuration guide](./configuration.md#2-packjson-keys); annotations start with `x-` |
| `stages[0].checks[1]: unknown keys ['place']` | a misspelt check key; checks do not accept `x-` keys | the required and optional keys are in [check types](./configuration.md#3-check-types) |
| `stages[0].checks[0]: undeclared rule 'BIL-UR-9'` | the check cites a rule that is not in `rules` | declare the rule first, or fix the ID |
| `rule BIL-UR-01: undeclared layer 'USE'` | the layer is not in `layers` | add it to `layers`, or fix the name |
| `derive.Amount: unknown function 'decimalminor'` | not in the function registry | `verigate functions` lists the names |
| `inputs.fields.memo: missing ['max_len']` | a field type's required key is missing | see the [input model](./configuration.md#5-input-model) |
| `expectation cites an undeclared layer or rule` | `expectation.layer` or `rule_id` is not declared | declare both |

Some problems appear only when judging. They are reported on the verdict, not as loader errors:

- A missing or altered schema makes the schema layer `Incomplete`.
- A missing input path without a `default`, or an unknown key in `lookup`, makes the layer `Error` and the case `Incomplete`.

Neither ever makes a case pass.

## 7. Review checklist before the rule owner approves

- [ ] Every rule sentence can be traced to a specification section (`x-sources`), and the rule owner has read them all.
- [ ] Every rule except the schema and outcome rules has at least one check, and every check cites the rule that it enforces.
- [ ] `reject_when` lists the codes in the specification's priority order.
- [ ] Each `derive` expression was written from the specification. Someone other than its author has read it against the specification.
- [ ] Every free-text output field has a `preserved` check.
- [ ] The schema is pinned by digest, and judging the base input passes the schema layer.
- [ ] The input model covers every input field that the specification constrains, with its limits and character sets.
- [ ] Every derived case passes on the reference build. Any case that does not is recorded, with an owner, as a defect or a specification question.
- [ ] `verigate leaves` reports no unconstrained leaf without a justification.
- [ ] Participant settings that differ from the defaults are written down next to the pack version.

## 8. Changing a pack later

A verdict can be interpreted only if you know which rules produced it. Every change to a pack therefore needs an identity, a review and new evidence.

- **Record the pack's identity with every piece of evidence:** `pack_id`, `version` and SHA-256, all three.
- **Treat any change to rule text, `reject_when`, `derive`, checks or settings defaults as a rule change.** Give it a new version and new evidence, and have the rule owner review the diff.
- **Record changes to the input model too.** Adding fields or values changes which cases are derived.
- **Freeze the verdicts of an approved pack before you change it.** Use a broad set of cases, and require the new version to reproduce the verdicts, except where an intended rule change explains the difference ([verdict parity](./verification.md#7-freeze-verdict-parity-before-you-change-the-oracle)). Never refresh a frozen digest just to make a test pass.
- **Do not edit generated or recorded files by hand.** Regenerate observations, verdicts and evidence.

## 9. Limits of this guide

- The tutorial is small and synthetic. A real interface has more fields, more codes and more open questions. Plan time for the questions as well as for the JSON.
- The tutorial's system was written from the same specification as the pack, by the same author. It shows how the tools work. It does not show that a pack catches defects in general.
- All three bundled packs were written by the toolkit's author ([how the bundled packs were made](./bundled-packs.md)). Nobody else has yet written a pack without help. If you do, the result, including what was hard, is the most useful feedback this toolkit can get.
