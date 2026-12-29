# ADR-I11 Make the oracle declarative and the factory domain-neutral (verigate and domain packs)

English | [日本語](./ADR-I11_declarative-oracle-and-domain-packs.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted; ran as each bank's oracle service on Azure on 2026-12-12 ([EV-ORACLE](../evidence/azure/EV-ORACLE.20261212.json)) |
| First issued/revised | 2026-11-25 |
| Related | PRD 14.1.3, 14.1.6; US-05, US-06, US-09, US-13, US-14; NFR-02, NFR-03; ADR-C01, E01, E06, E07, I02, I04, I12 |

This record is for engineers who change verification rules or want to verify a different kind of migration. The oracle, the independent judge of test results, no longer contains hand-written rules. A general engine called verigate reads the rules from a data file, the domain pack. The new oracle reproduces every recorded verdict of the old one.

## Context and options

The oracle consisted of 387 hand-written lines (`engine.py`, `reference.py`). It worked for one message type, one legacy format and two fictional banks. The rules in the kit were only prose.

This caused two problems:

- **The results proved less than they seemed to.** One author wrote the defects, the cases, the expectations and the oracle. Headline results such as 24/24 mutants detected and 20/200 cases caught at L4, the omission layer, were therefore true by construction.
- **Nothing could be reused.** Even a third bank needed new code, because the bank identifiers (BICs) were hard-coded and the character set had only two possible values.

| Option | Decision |
| --- | --- |
| Keep the hand-written oracle and document it | Rejected: rules stay code, and reuse means copy and edit |
| Schemas only (XSD / JSON Schema) | Rejected as the whole oracle: they miss Bank-B's truncation, which is valid under the XSD. Kept as layer L1 |
| Property-based testing library | Not the oracle: properties are code, with no verdicts by layer that cite rules, and no Unknown. Boundary derivation borrows the idea |
| LLM as judge | Rejected: LLMs never decide pass/fail (PRD) |
| Off-the-shelf mutation tool | Not selected: it ignores suite coverage, the separation of crashes and the boundary between the system under test and the twin. A set of operators in 270 lines is enough and works offline |
| **Domain-neutral engine + data-only packs + suites and probes derived from the specification + adequacy measured by source mutation** | Selected |

## Decision

**A core without domain knowledge.** `accelerator/` (`verigate`) contains:

- a closed expression language written in JSON;
- a loader that rejects references to undeclared rules;
- the layered engine, whose verdict semantics are fixed;
- adapters, derivation of suites and probes, verification of claims, and measures of adequacy.

The [accelerator README](../../accelerator/README.md) describes them. Packs contain no code. Tests enforce this and the boundary defined in [ADR-I12](./ADR-I12_self-contained-accelerator-one-way-dependency.md).

**The payment rules become a pack.** DemoProfile v1 is now `accelerator/packs/payments_iso20022/pack.json`. `tools/gen_kit.py` copies it byte for byte to `kit/rules/demo-profile-v1.json`, so the signed kit carries rules that can be executed. `factory.oracle.engine.Oracle` is a 43-line adapter, and `reference.py` is gone. The image boundary, the location of the golden files and the API are unchanged.

**A third bank needs only a profile.** BICs are now data in the profile, and `legacy_charset` can be any name. A test shows this. The twin also no longer claims to simulate delayed responses, which it never modelled.

**A parity gate protects the change.** The declarative oracle reproduces all 7,481 frozen verdicts of the hand-written one (tests/test_oracle_parity.py, EV-PARITY). CI fails if any qualification, finding, note or order changes.

**Evidence.** `make accelerator-eval`, part of `make eval`, writes EV-PARITY, EV-DERIVED, EV-MUTATION and EV-PORTABILITY. Reviewed copies go to `docs/evidence/local/`.

**A second, unrelated domain.** `orders_edi` converts fixed-width orders for a JSON API. It runs with zero changes to the engine. ADR-I12 later added a third domain, written after the engine.

## Consequences and validation

These results are local and use synthetic data ([evidence index](../evidence/README.md#accelerator-verigate-adr-i11)):

| Measurement | Payments | Orders |
| --- | --- | --- |
| Parity with the hand-written oracle | 7,481/7,481 | — |
| Defective builds caught by derived suites | 4/4 hidden-defect builds | Both defects |
| Defective builds caught by hand-authored suites | 1/4 (200-case mandatory suite) | None |
| Mutant kill rate, hand-authored cases only → with generated cases added | 0.573 → 0.745 (probes and derived cases) | 0.585 → 0.908 (derived cases) |

In the sample, the pacs.008 `MsgId` is the only output field that no rule constrains.

**The derived cases raised questions for the rule owner.** They exposed behavior of the “correct” gateway that the rules do not specify:

- Identifiers over 35 characters and address lines over 70 characters are silently truncated.
- An empty address line produces XML that is invalid under the XSD.
- A control character in an identifier raises an unhandled exception.

DemoProfile, the kit cases, the golden files and the evidence are not changed to hide these findings.

**Burdens.**

- Pack authors must learn a small expression language.
- Logic beyond its functions needs a reviewed addition to the core, never code in a pack.
- Mutation adds about 4 minutes to `make eval`.

**Unproven.**

- A pack written by a third party without help.
- Blind evaluation: the input models were written after the defects were known.
- Larger suites.
- The other two packs on Azure.

## Reassessment and sources

Reassess this decision when any of these happens:

- a pack needs a function that does not exist;
- a third party adopts verigate;
- the oracle image is redeployed;
- parity must be broken deliberately. Record this as a new pack version with new evidence, and never refresh the parity fixture to make a test pass.

Sources:

- [White paper](../../accelerator/docs/white-paper.md), [accelerator evidence](../../accelerator/evidence/README.md)
- Barr et al., "The Oracle Problem in Software Testing: A Survey", IEEE TSE 41(5), 2015, <https://doi.org/10.1109/TSE.2014.2372785>
- Jia and Harman, "An Analysis and Survey of the Development of Mutation Testing", IEEE TSE 37(5), 2011, <https://doi.org/10.1109/TSE.2010.62>
