# Configuring verigate: packs, participant settings and the CLI

English | [日本語](./configuration.ja.md)

This guide is a reference for people who write or maintain a pack or run verigate from the command line. Use it to look up what a key, a check type, a function or a command does and what happens when it is wrong. You do not need to read it from start to end.

| To look up | See |
| --- | --- |
| which files a pack has and what each key of `pack.json` means | sections 1 and 2 |
| how to write checks and expressions | sections 3 and 4 |
| how to describe inputs so that test cases can be derived | section 5 |
| how to judge participants that run with different values | section 6 |
| the format of the records that the CLI reads and writes | section 7 |
| commands and exit codes | section 8 |

If you are writing your first pack, start with the [authoring guide](./authoring.md), which builds one from a specification. To check a new domain step by step with a finished pack, follow the [verification guide](./verification.md).

The examples use the bundled synthetic Customer API pack, [packs/api_v2](../packs/api_v2/pack.json). Run the commands from the toolkit's root directory.

## 1. The files of a pack

A pack is a directory, and only `pack.json` is required. A pack contains data only, never code. The toolkit's tests reject any other file type in a pack.

| File | Required | Purpose |
| --- | --- | --- |
| `pack.json` | yes | Rules, layers, observation keys, output format and schema, reference model, checks, replay expectations, input model |
| `schemas/…` | when the output has a schema | The pinned JSON Schema or XSD. Its SHA-256 is in `pack.json`; a missing or altered file makes the schema layer `Incomplete` |
| `cases.jsonl` | no | Hand-authored cases, one JSON object per line (section 7) |
| `golden/expectations.json` | no | Hand-written expected outcomes that override the reference model (section 7) |

## 2. `pack.json` keys

The loader validates the whole file when it reads it. An unknown key, an undeclared layer or a check that cites an undeclared rule is a configuration error. verigate reports it before it judges anything, so it never appears as a verdict. Keys that start with `x-` are ignored at the top level, so you can annotate a pack.

| Key | Required | Meaning |
| --- | --- | --- |
| `schema` | no | Must be `verigate.pack/v1` when present |
| `pack_id`, `version` | yes | Identity of the rules. Record both in every piece of evidence, with the pack's SHA-256 (`verigate validate` prints it) |
| `profile_id`, `status`, `description` | no | Free text for reviewers |
| `settings` | no | Default parameters, for example code tables, that expressions read with `{"param": …}`. Participants can override them (section 6) |
| `rules` | yes | List of `{rule_id, layer, text, severity?}`. `text` is the reviewed sentence that every finding cites |
| `layers` | yes | Ordered layer names, which you choose (below) |
| `observation` | no | Names of the keys in an observation: `outcomes` (default `outcomes`), `accepted` (`accepted`), `reason` (`reject_reason`) and `output` (`output`) |
| `output` | yes | `format` (`xml` or `json`); `aliases` (short names for path prefixes); `namespace` for XML; and `schema` |
| `output.schema` | no | The pinned schema: `{layer, rule_id, path, sha256, url?, ref?}` (below) |
| `expectation` | yes | Reference model for the outcome, accept or reject: `{layer, rule_id, reject_when, idempotency?}` (below) |
| `derive` | no | Reference model for the output values: named expressions that compute each expected value from the input. Checks read them with `{"ref": name}` |
| `stages` | no | Ordered groups of checks: `{name, derive?, checks}` (below) |
| `replay` | no | Expectations for resends and asynchronous statuses (below). Omit it when the domain has no replay |
| `inputs` | no | The input model used to derive boundary cases and the probe catalogue (section 5) |

In this guide, a `?` after a key means that the key is optional. The rest of this section explains the keys marked "below".

**`layers`.** A layer groups related findings in a verdict. The names are yours to choose. The payments pack uses `L1`…`L5` and `EXP`; the Customer API pack uses `SCHEMA`, `USAGE`, `MAPPING`, `LOSS` and `OUTCOME`.

**`output.schema`.** `path` is relative to the pack and may not leave it. `sha256` pins the exact file. If a schema may not be redistributed, add a `url` (https only). `verigate fetch-schema` then downloads the schema and checks its digest.

**`expectation`.** `reject_when` is an ordered list of `{code, when}`. The first `when` that is true gives the expected rejection code. If none is true, the input is expected to be accepted.

Add `idempotency: {key, conflict_code}` if the system must recognise a resend by its key. The expected outcome then depends on the content:

- the same key with the same content is accepted again, and must create nothing new;
- the same key with different content is rejected with `conflict_code`.

**`stages`.** Stages run in order. With `derive: true`, the reference model is computed before the stage's checks. An error inside a stage stops the remaining stages, and the affected layers become `Error`.

**`replay`.** The replay layer is judged for cases with `kind: "replay"` or with more than one step. It compares what the system recorded for each key, such as a payment or order ID, with what you expect.

| Key of `replay` | Meaning |
| --- | --- |
| `layer` | The layer that receives the findings |
| `ledger`, `statuses` | Names of two observation keys. The first holds a map from key to `{"count": n}`, the second a map from key to the last status |
| `max_settlements` | How often one key may be settled (default 1) |
| `final_status` | The status every accepted key must reach |
| `intermediate` | Map from a status to the rule cited when a key stops there |
| `settled_twice_rule`, `uncorrelated_rule`, `final_status_rule` | The rules cited when a key is settled too often, has no status, or stops at a status that is neither final nor listed in `intermediate` |
| `key_display_len` | How many characters of a key appear in findings (default 8) |
| `scenarios` | Names offered to agents as `response_pattern` probes |

**Paths.** JSON paths are dotted, and `[]` selects every element of an array: `tags[]`, `lines[].amount`. XML paths use `/` and may start with an alias: `tx:RmtInf/Ustrd`. `out` uses the first value at the path, `out_all` every value.

## 3. Check types

A check compares the produced output with what the pack expects and reports a finding when they differ. Every check has `type`, `rule_id` and `layer`. It may also have `when`, an expression; if it is false, the check is skipped. Any key not listed here is rejected.

| Type | Required keys | Optional keys | Fails when |
| --- | --- | --- | --- |
| `present` | `fields` (label → expression) | | an expression is empty or missing (one finding per label) |
| `all_equal` | `pairs` (list of `[a, b]`), `field`, `kind` | | any pair differs |
| `equals` | `expected`, `actual`, `field` | `kind`, `render` (`short` cuts values to 80 characters in findings; `raw` keeps them) | the values differ |
| `decimal_places` | `value`, `places`, `field` | `kind` | the number of decimals is not `places` (skipped when the value is absent) |
| `no_control_chars` | | `kind` | any text leaf of the output contains a control character |
| `max_count` | `values`, `max`, `field` | `kind`, `report` (false hides the counts in the finding) | there are more than `max` values |
| `decimal_equals` | `amount`, `currency`, `expected_amount`, `expected_currency`, `field` | `kind` | the amount is not the same decimal, or the currency differs |
| `preserved` | `expected`, `actual`, `field` | `stuffing` (`{rule_id, min_len, exclude}`) | the text was truncated or altered (lists: any element differs) |

Use `stuffing` with `preserved` when a system might push the overflow into an unrelated field. The check then also searches the other text fields for the missing part and reports it as `stuffed`.

The results of all checks combine into one verdict for the case. The rules for this are fixed and the same for every pack:

1. If any layer is `Fail`, the case is `Failed`.
2. Otherwise, if any layer is `Error` or `Incomplete`, the case is `Incomplete`, never `Passed`. Typical causes are a missing schema, a missing observation or an exception in the oracle, the engine that decides pass or fail.
3. Otherwise the case is `Passed`.

## 4. Expression language

Expressions compute values inside a pack: expected values, rejection conditions and the inputs of checks. An expression is a JSON scalar, a list of expressions, or an object with exactly one operator.

The language is deliberately small, so that a reviewer can read a pack and loading one cannot run code. A pack cannot define functions or import anything. Nesting is limited to 32 levels and regular expressions to 256 characters. Unknown operators and functions are rejected when the pack is loaded. Run `verigate functions` to list what the installed version offers.

An object with one of these operators has the value shown:

| Operator | Value |
| --- | --- |
| `const` | a literal (use it for literal lists and objects) |
| `input` | a value of the case input, by dotted path. `default` is used when the value is missing; without it, a missing path is an oracle `Error` |
| `param` | a setting (section 6) |
| `item` | a field of the current element inside `map` (`""` is the element itself); takes `default` like `input` |
| `ref` | a value of the reference model (`derive`), in a stage with `derive: true` |
| `out`, `out_all` | the first value, or every value, at a path in the produced document |
| `out_attr` | `[path, name]`: an attribute of the first element at a path (XML) |
| `concat` | concatenation of lists |
| `map` | `{over, do}`: evaluates `do` for each element of `over` |
| `fn` | `{fn, args}`: a call to one of the functions below |

`fn` evaluates its arguments first. For `if`, this means that both branches are always evaluated, so an error in the branch you do not need still counts.

These are the functions that `fn` can call. Where the order or meaning of the arguments is not obvious, they are listed in brackets.

| Group | Functions |
| --- | --- |
| Text | `nfkc` (Unicode NFKC, then trimmed), `lower`, `upper`, `strip`, `len`, `str`, `int`, `join` (items, separator), `slice` (value, start, stop?), `chunks` (text, size), `startswith`, `matches` (text, regular expression), `digits` (only digits), `has_control` (text or list) |
| Dates | `valid_date_yyyymmdd`, `iso_date_from_yyyymmdd` |
| Numbers (exact decimals, no floating point) | `decimal` (or none), `decimal_minor` (minor units, decimals), `format_minor` (minor units, decimals → text), `add`, `sub`, `mul`, `sum`, `max`, `min` |
| Logic and comparison | `eq`, `ne`, `lt`, `le`, `gt`, `ge`, `not`, `or`, `any`, `all`, `in`, `not_in`, `if` (condition, then, else), `coalesce`, `is_none`, `is_int` |
| Tables and collections | `lookup` (key, table, default?), `get` (table, key, default), `unique`, `range` |

Two functions need care:

- `matches` is anchored at the start only. Use `\Z` in the regular expression to anchor the end.
- `lookup` without a default turns an unknown key into an oracle `Error`, never a pass.

If a rule needs logic these functions cannot express, add a function to the core as a reviewed change with tests. Do not put code in a pack. This friction is deliberate.

## 5. Input model

The input model describes valid inputs. From it, verigate derives boundary cases and the probes (test requests) that an agent may make, so that nobody has to think of each case by hand.

`inputs` has these keys:

- `base`: one valid input;
- `fields`: a map from a path to the definition of that field. A path such as `tags[]` or `lines[].qty` addresses the first element of a list;
- `resend_change` (optional): the field that a `resend` probe with the variant `changed` changes.

Each field may list the `rules` it exercises. Derived cases and probes cite them. The field type decides which boundary values are generated:

| Type | Required | Optional | Derived boundary values |
| --- | --- | --- | --- |
| `text` | `max_len` | `min_len` (default 0), `charsets` (`ascii`, `halfwidth-kana`, `fullwidth-kana`, `latin-accented`; default `ascii`) | for each charset: lengths min, max(min, 1), max and max+1; blank when `min_len` > 0; a control character |
| `int` | `min`, `max` | | min, min−1, max, max+1, zero |
| `digits` | `len` | | all zeros, leading zero, all nines, one digit short, one digit long, a non-digit |
| `pattern` | `valid`, `invalid` | | each listed value |
| `enum` | `values` | `invalid` | each value and each invalid value |
| `date` | `valid`, `invalid` | | each listed value |
| `list` | `max_items` | `min_items` | counts min, min−1, 1, max and max+1, made of copies of the base element |

`verigate derive` produces one case for each field and boundary value, plus the unmodified base input. The expectations come from the reference model, so nothing is written by hand.

`verigate catalog` derives the typed probes that an agent may request. A plan with more than 12 probes is refused as a whole.

## 6. Per-participant settings

Participants (banks, sellers or tenants) may run the same interface with different parameters, such as a code table, a currency list or a name order. The pack's `settings` are defaults. Pass a participant's own values when you judge its output:

- on the command line: `verigate judge … --settings '{"name_order": "family_given"}'` (`verigate leaves` accepts it too);
- in Python: `Oracle(pack, golden, settings={"name_order": "family_given"})`.

**Settings are part of the expected value.** With the wrong settings, a correct system looks broken. In the Customer API example, one tenant shows the family name first. Its build is correct, but it fails 8 of 12 hand-authored cases when it is judged with the default settings.

**The override is shallow.** Each top-level key you pass replaces the pack's value as a whole. To change one entry of a table, pass the whole table.

Store the settings you judged with next to `pack_id`, `version` and the pack's SHA-256 in every piece of evidence. Review changes to them like rule changes.

## 7. Cases, observations and golden expectations

These are the files you exchange with verigate. Cases say what to send, observations record what the system did, and golden expectations optionally state the outcome by hand. Case and observation files are JSON Lines, with one object per line. The golden file is a single JSON object.

| Record | Shape |
| --- | --- |
| Case | `case_id` (or `template_id`); `input`, or for multi-step cases `inputs` plus `steps: [{"send": name}, …]`; `kind` (`convert` or `replay`); and optionally `intent`, `rule_ids`, `scenario` |
| Observation | `{"case_id": …, "observation": {…}}` (below) |
| Golden | `{template_id: {"steps": [{"accepted": true}, {"accepted": false, "reject_reason": "E-ID"}]}}` |

Inside `observation`, use the key names that the pack declares (section 2). Under the pack's `outcomes` key, write one object per step with the pack's `accepted`, `reason` and `output` keys. For replay, add the pack's `ledger` and `statuses` keys. A case without an observation counts as `Incomplete`.

The Customer API pack renames these keys to `responses`, `ok`, `error` and `body`, so one of its observations looks like this:

```json
{"case_id": "A001", "observation": {"responses": [{"ok": true, "error": null, "body": "{\"id\": \"CUS0001234\", …}"}]}}
```

Your own test runner produces observations from the system under test. For the bundled examples, `verigate simulate` plays that role.

## 8. Command line

| Command | Purpose |
| --- | --- |
| `verigate validate PACK` | Load and validate a pack; print its id, version, SHA-256 and layers |
| `verigate derive PACK [--out FILE]` | Write the derived boundary suite |
| `verigate catalog PACK [--baseline]` | Print the probe catalogue. With `--baseline`, also print the fixed no-AI sweep (a fixed plan that tries set probes in order) |
| `verigate judge PACK --cases FILE --observations FILE [--golden FILE] [--settings JSON] [--out FILE]` | Judge recorded observations; print a summary and write verdicts |
| `verigate leaves PACK --cases FILE --observations FILE --case-id ID [--golden FILE] [--settings JSON]` | Test which single values of one accepted output no rule constrains (output-leaf sensitivity) |
| `verigate functions` | List the expression operators and functions |
| `verigate fetch-schema PACK` | Download a pinned schema from its `url` and verify its digest |
| `verigate simulate {orders,api} --build B --cases FILE --out FILE [--settings JSON]` | Run a bundled example system and record observations |
| `verigate demo [--domain {orders,api}] [--packs DIR] [--mutation]` | Demonstrate the whole flow on the bundled packs |
| `verigate evaluate (--out DIR \| --check DIR) [--only ID] [--packs DIR]` | Regenerate the toolkit's own evidence; with `--check`, fail if it is stale |

The exit code tells a script or a CI job what happened:

| Exit code | Meaning |
| --- | --- |
| `0` | Success |
| `1` | An invalid pack, a judged case that did not pass, or stale evidence |
| `2` | A usage error. This includes bundled packs that cannot be found outside a source checkout; pass `--packs` |

The following commands show a typical sequence: validate a pack, derive cases, record observations and judge them. The last command uses the wrong settings on purpose and ends with exit code 1. The toolkit's tests run the commands exactly as written, with `$OUT` as a temporary directory.

```bash
verigate validate packs/api_v2
verigate functions
verigate derive packs/api_v2 --out "$OUT/derived.jsonl"
verigate simulate api --build v2-1.0 --settings '{"name_order": "family_given"}' --cases packs/api_v2/cases.jsonl --out "$OUT/tenant-jp.jsonl"
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl" --settings '{"name_order": "family_given"}'
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl"  # exit 1: judged with the wrong participant settings
```
