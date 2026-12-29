# How the bundled packs were made

English | [日本語](./bundled-packs.ja.md)

Read this page before you rely on a number in the [evidence](../evidence/README.md). The toolkit ships three synthetic packs, two example systems and the evidence measured on them. One person wrote all of it and knew the defects in advance. The evidence therefore shows that the mechanism works. It does not show how often the mechanism finds defects that nobody knew about.

The page records where each pack came from, which files were written by hand and which were derived or measured. If you are writing your own pack, sections 2 to 4 also serve as worked examples next to the [authoring guide](./authoring.md).

Three facts apply to everything below:

- **Everything is fabricated.** No pack, format, schema, case or example system comes from a real organisation, a real interface or real data. DemoProfile v1 is not CBPR+ or any payment rail's usage guideline. The orders format is not any EDI standard, and the customer API is not any vendor's API.
- **One author wrote all of it.** That covers the engine, the three packs, the example systems, their seeded defects, the hand cases and the golden file (hand-written expected outcomes). The author already knew the defects when writing the input models, from which test cases are derived. The results are therefore not blind.
- **The rules are the specification.** Only the payments case study has a separate specification document. For the orders and customer API packs, the rule sentences in `rules` are the specification. The author made them up to resemble a common migration.

## 1. Summary

The three packs imitate three different migrations. The first two were written together with the engine; the third was written after the engine was finished.

| | [payments_iso20022](../packs/payments_iso20022/pack.json) | [orders_edi](../packs/orders_edi/pack.json) | [api_v2](../packs/api_v2/pack.json) |
| --- | --- | --- | --- |
| Migration it imitates | a shared bank gateway moving to an ISO 20022 payment rail | a retail platform moving suppliers off a fixed-width order export | a SaaS provider serving a new API version over old records |
| Input → output | fabricated legacy credit transfer (LGW-1) → `pacs.008.001.08` XML, plus `pacs.002` status handling | fabricated fixed-width order ("ORD-1") → fictional Order API v2 JSON | fictional Customer API v1 record → fictional Customer API v2 JSON |
| Where the rules came from | DemoProfile v1, the case study's own usage profile, first implemented as a hand-written oracle (section 2) | written by the author for this toolkit (section 3) | written by the author for this toolkit (section 4) |
| When | with the engine, to replace the case study's hand-written oracle | with the engine, as a second domain | after the engine was finished |
| Size (`pack.json`) | 1,370 lines; 23 rules, 26 checks, 14 rejection entries, 13 input fields | 1,267 lines; 20 rules, 19 checks, 13 rejection codes, 12 input fields | 789 lines; 12 rules, 11 checks, 9 rejection codes, 9 input fields |
| Output schema | official ISO 20022 XSD, pinned by SHA-256, **not bundled** (`verigate fetch-schema`) | written by the author (101 lines) | written by the author (75 lines) |
| Hand cases / golden | none bundled; the case study has 200 mandatory cases per bank and golden expectations for each | 12 cases / 12 golden expectations | 12 cases / none |
| Replay layer | yes (settlement) | yes (order confirmation) | no |
| Example system | none bundled; the case study's gateway builds | [orders.py](../src/verigate/examples/orders.py): `ord-1.0` correct, `ord-0.9` with two seeded defects | [api_upgrade.py](../src/verigate/examples/api_upgrade.py): `v2-1.0` correct, `v2-0.9` with three seeded defects |
| Evidence | case study (frozen): [EV-PARITY](../evidence/case-study/EV-PARITY.json), [EV-DERIVED](../evidence/case-study/EV-DERIVED.json), [EV-MUTATION](../evidence/case-study/EV-MUTATION.json) | regenerated: [VG-DERIVED](../evidence/VG-DERIVED.json), [VG-MUTATION](../evidence/VG-MUTATION.json), [VG-PORTABILITY](../evidence/VG-PORTABILITY.json) | regenerated: the same three files |

The sizes are those recorded in [VG-PORTABILITY](../evidence/VG-PORTABILITY.json). "Rejection entries" counts `reject_when` entries. The payments pack uses some ISO reason codes in more than one entry, so the number of entries is not the number of codes.

## 2. payments_iso20022: from a hand-written oracle to a pack

**Origin.** The toolkit was first built for a case study: a fictional consortium of regional banks moving a shared payment gateway to an ISO 20022 rail. The case study fabricated a legacy gateway with its own record layout (LGW-1). It also defined its own usage profile for `pacs.008.001.08` and `pacs.002`, called DemoProfile v1. The rules of the pack are the rules of that profile. They came from three sources:

1. **The official ISO 20022 message definitions and XSD.** They fix element names, types and the schema layer.
2. **The case study's requirements.** They set invariants that a schema cannot check:
   - amounts are exact decimals;
   - business identifiers and parties are preserved;
   - nothing is silently truncated or changed in meaning;
   - invalid input is rejected for the expected reason;
   - technical acceptance is not treated as settlement;
   - a resend never settles twice.
3. **The case study's own choices,** where neither of the above decides. Examples are the single settlement currency, the character limits and the ISO reason code for each rejection.

**How it was made.** The pack replaced an oracle (the component that decides pass or fail) that was written in code. The work had five steps.

1. **Hand-written oracle first.** The case study's first oracle was 387 lines of Python: 302 lines of judging code and an 85-line reference model. It was specific to one message type and two banks. Its rule file was descriptive text only.
2. **Rules transcribed into data.** While building the engine and the expression language, the author rewrote each rule of DemoProfile v1 as part of a pack:
   - each rule sentence became an entry in `rules`;
   - each rejection became a `reject_when` entry with its ISO reason code;
   - each mapping became a `derive` expression;
   - each check became a check in layers L1 to L5 and EXP;
   - the replay expectations went into `replay`.
3. **Parity as the acceptance test.** Before the pack replaced the hand-written oracle, both judged the same corpus of 7,481 verdicts in 42 groups. The corpus covered both banks, all seven gateway builds, twelve mutants per correct build, the reference-only path, a missing-XSD path, baseline and extra probes, and nine malformed observations. Every verdict, finding, note and ordering matched on the first run ([EV-PARITY](../evidence/case-study/EV-PARITY.json)). The case study's oracle code became a 43-line adapter.
4. **Input model added later.** The input model (13 fields) was written after the case study's hidden defects were known. The 85 derived cases detected all four hidden-defect builds. The 200-case mandatory suite had detected one ([EV-DERIVED](../evidence/case-study/EV-DERIVED.json)).
5. **Specification questions recorded.** Six derived cases did not pass on the builds believed correct. They exposed four kinds of behaviour that DemoProfile v1 does not specify:
   - identifiers longer than 35 characters are accepted and silently truncated;
   - an empty address line produces XSD-invalid XML;
   - address lines longer than 70 characters are silently truncated, although the profile declares a 70-character limit and no rejection;
   - a control character in an identifier makes the gateway raise an unhandled exception.

   They are recorded as questions for the rule owner. The pack, the case study's cases and its golden expectations were not changed to make them pass.

**What was written by hand.** The pack was. So were the case study's 200 mandatory cases per bank and their golden expectations, with one explicit expected outcome per case template. The same author wrote them, and they are not bundled here.

**What was not.** The XSD is official. Its redistribution terms could not be confirmed, so it is not bundled either. Download it with `verigate fetch-schema packs/payments_iso20022`.

## 3. orders_edi: a second, unrelated domain

**Origin.** The author needed a second domain to test whether the engine was tied to payments, and chose one with an unrelated shape. A retail platform's sellers send orders as a fixed-width export ("ORD-1"). They must move to a JSON order API ("Order API v2"), which confirms orders asynchronously. The format, field widths, codes and API are invented. There is no specification document apart from the rule sentences in the pack.

**How it was made.** The pack took one sitting to write. It was written alongside the engine, so on its own it could not show that the engine was domain-neutral. The white paper's [appendix C](./white-paper.md#appendix-c-how-the-toolkit-works) reports what the third domain, written later, showed.

The author wrote all of the following:

- 20 rule sentences in the same layer scheme as payments: L1 schema, L2 usage, L3 mapping and invariants, L4 loss, L5 replay and EXP outcome. They include a postal code that keeps its leading zeros and a total over all lines;
- the Order API v2 JSON Schema (101 lines), pinned by SHA-256;
- `reject_when` (13 codes), `derive`, the checks, `expectation.idempotency` and `replay`;
- the example system [orders.py](../src/verigate/examples/orders.py) (210 lines), which converts the export and includes an order-API twin (a simulated order API);
- 12 hand cases and a golden file with 12 expected outcomes;
- the input model (12 fields), written knowing the seeded defects.

The example system has two builds. `ord-1.0` is correct. `ord-0.9` has two seeded defects:

- the postal code is parsed as an integer, so a leading zero is lost;
- the total is computed from the first page of 20 lines only.

**Result.** The 12 hand cases pass both builds, so they miss both defects. 3 of the 75 derived cases fail `ord-0.9`, and every derived case passes `ord-1.0` ([VG-DERIVED](../evidence/VG-DERIVED.json)).

## 4. api_v2: a third domain, written after the engine was finished

**Origin.** The engine grew up with payments and orders, so "domain-neutral" might only have meant "fits those two". To test that, the author wrote a third pack after the engine was finished. The domain is a facade that serves legacy Customer API v1 records as Customer API v2 responses. Both API versions are invented.

The author made the pack differ from the first two on purpose:

- different layer names (SCHEMA, USAGE, MAPPING, LOSS, OUTCOME);
- different observation keys (`responses`, `ok`, `error`);
- no replay layer and no golden file;
- a status code table;
- a name order for each participant, which changes the expected display name.

**How it was made.** It also took one sitting to write. The author wrote all of the following:

- 12 rule sentences, the Customer API v2 JSON Schema (75 lines), `reject_when` (9 codes), `derive` and 11 checks;
- the example system [api_upgrade.py](../src/verigate/examples/api_upgrade.py) (120 lines);
- 12 hand cases;
- the input model (9 fields), written knowing the seeded defects.

The example system has two builds. `v2-1.0` is correct. `v2-0.9` has three seeded defects:

- the display name is cut to a 48-character column;
- a negative balance is split with floor division (`-0.50` becomes `-1.50`);
- only the first page of five tags is copied.

**What it exposed.** The pack needed no change to the pack loader, the expression language, the engine, the format adapters or the derivation of suites and probes. It did expose one hard-coded assumption in a measurement helper. Output-leaf sensitivity, which looks for output values that no rule constrains, read the observation key `outcomes` directly. The helper now takes the pack's key ([VG-PORTABILITY](../evidence/VG-PORTABILITY.json)).

**Result.** The pack was run for two tenants, one of which shows the family name first.

- The 12 hand cases pass both builds for both tenants, so they miss all three defects.
- 7 of the 52 derived cases detect the three defects, and every derived case passes on the correct build ([VG-DERIVED](../evidence/VG-DERIVED.json)).
- Settings matter. If the correct output of the family-name-first tenant is judged with the default settings, 8 of the 12 hand cases fail ([verification guide, step 4](./verification.md#4-judge-every-participant-with-its-own-settings)).

## 5. What was written by hand, derived or measured

Use this table to find out how far you can check each asset yourself.

| Asset | How it was made | How to check or regenerate it |
| --- | --- | --- |
| `packs/*/pack.json` | written by hand by the author | `verigate validate PACK` prints the ID, version and SHA-256 |
| `packs/orders_edi/schemas/`, `packs/api_v2/schemas/` | written by hand by the author for the invented APIs | the SHA-256 is pinned in `pack.json`; a changed file makes the schema layer `Incomplete` |
| ISO 20022 XSD (payments) | official, downloaded and not bundled | `verigate fetch-schema packs/payments_iso20022` checks the pinned SHA-256 |
| `packs/*/cases.jsonl` | written by hand: 12 named scenarios each | — |
| `packs/orders_edi/golden/expectations.json` | written by hand: 12 expected outcomes | a disagreement with the reference model is recorded on the verdict |
| Example systems and seeded defects | written by hand; the defects were chosen by the author | — |
| Derived suites and probe catalogues | derived from each pack's input model when run; not committed | `verigate derive PACK`, `verigate catalog PACK` |
| [VG-*.json](../evidence/README.md#toolkit-evidence-regenerated) | measured by `verigate evaluate`, deterministic, without timestamps | `verigate evaluate --check evidence` |
| [case-study/](../evidence/case-study/PROVENANCE.json) | measured on the case study's system; frozen copies | the tests check each file's SHA-256 against `PROVENANCE.json` |

## 6. What this means for the evidence

- **Detection results are not blind.** The input models were written after the seeded and hidden defects were known. The results show that the mechanism works, not how often it finds defects that nobody knew about.
- **A shared misreading would not show.** The same person wrote the reference models and the example systems from the same rule sentences. If both read a rule the same wrong way, they agree, and every case passes. Golden expectations normally reduce this risk. Here the same author also wrote the golden file for orders and the case study's golden expectations, so they reduce it less than independent ones would.
- **Portability was tested by the author only.** The third pack shows that the engine was not overfitted to two domains. Whether someone else can write a pack without help is still an open test. The [authoring guide](./authoring.md) is written for that person.
- **The case-study numbers cannot be regenerated here.** They need the case study's system. The files are therefore frozen, and tests check their digests instead of reproducing the numbers.
