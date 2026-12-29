# verigate: a declarative test oracle for AI-assisted migration verification

English | [日本語](./README.ja.md)

**What it is.** verigate is a Python toolkit that judges migration test results against rules that people can review. It finds output that has a valid format but lost or changed data, and tests that expect the wrong thing. It needs no cloud and no AI.

**Why use it.** You get repeatable verdicts that name the broken rule, boundary tests generated from the same rules, and an approval step that refuses unless all the evidence you require is there. The savings in effort have not been measured.

**Who it is for.** Migration delivery teams, solution architects and test leads who replace something that many participants use, and data engineers who convert records or messages to XML or JSON. It judges one record or message at a time and does not reconcile whole tables.

## Why a green test run is not enough

You are replacing a message converter, a gateway or an API, and many participants depend on it. Each of them has its own settings. You have to show that the new implementation behaves like the old one for every participant. A green test run is weak proof: the output can be valid and still have lost data, and the test itself can expect the wrong thing.

verigate judges the output of the new system against rules that a reviewer can read. You describe the domain in a **pack**, a JSON file that contains rules, checks and a reference model that computes the expected values. The engine judges what your system produced, layer by layer, and names a declared rule in every finding. From the same pack it derives boundary tests and the list of tests that an AI agent may request. No LLM decides a result.

Here is what that shows on the bundled customer API example. Twelve responses from a correct build pass all twelve checks when they are judged with the tenant's own name order. Judged with the default order, the same responses fail eight of them. No response changed; the test was asking the wrong question. **Before you change a failing API, check which tenant the test is judging.**

To see it yourself:

1. [Set up locally](#3-quick-start) and run `verigate demo --domain api`. Look at `tenant_jp_correct_build_judged_with_default_settings`, not at the wave status.
2. [Judge the same observations twice](./docs/verification.md#4-judge-every-participant-with-its-own-settings), and save the participant settings with the pack version. Then use the defective build to test coverage, which is a separate question.
3. Before you write a pack, [read the white paper](./docs/white-paper.md). It helps you decide which differences matter, who resolves an ambiguous rule, and when a simpler contract test is enough.

| | |
| --- | --- |
| Status | Working code on synthetic data. The engine and the payments pack ran as the case study's oracle service on Azure on 2026-12-12 ([white paper, section 8](./docs/white-paper.md#8-separating-judging-from-exploring-has-a-price-for-every-participant)). It is not a product, and no third party has reviewed it |
| Main limits | The author wrote all the packs and knew the defects, so the results are not blind. Read the [known constraints](#8-known-constraints) and [when not to use it](#9-when-not-to-use-it) before you adopt it |
| Language and dependencies | Python 3.13, `lxml`, `jsonschema`. No cloud or model calls |
| Licence | [MIT](./LICENSE) for this implementation. Third-party dependencies and ISO schemas keep their own terms. ISO schemas are not bundled |

| If you want to | Read |
| --- | --- |
| Decide whether the approach fits | White paper: [Before you add tests, find out why the pass count misleads you](./docs/white-paper.md) |
| Write a pack from a specification | [Authoring guide](./docs/authoring.md), with a tutorial |
| Verify a new domain step by step | [Verification guide](./docs/verification.md) |
| Look up a key, check, function or command | [Configuration guide](./docs/configuration.md) |
| See who wrote the bundled packs, and from what | [How the bundled packs were made](./docs/bundled-packs.md) |
| Check the numbers | [Evidence](./evidence/README.md) |

## 1. What problem it solves

verigate comes from a case study with synthetic data on a payment-rail migration. It exposed three weaknesses in the way we tested, and they are the reasons for the design of this toolkit. They are a different list from the three reasons why a pass count misleads, which the [white paper](./docs/white-paper.md) covers.

1. **The format is right, but the meaning is lost.** A converter produced ISO 20022 XML that was valid against the schema, but it cut remittance information at 140 characters. The [frozen evaluation](./evidence/case-study/EV-ORACLE.json) records that 20 of the 200 mandatory cases failed `MAP-RMT-01`.
2. **The oracle is code that fits one scenario.** An oracle is whatever decides pass or fail. Our first one was 387 lines of Python, specific to one message type and two banks. Its rule file was only descriptive text. To reuse it, we would have had to rewrite it.
3. **Authors grade their own homework.** The same person wrote the defects, the tests that find them, the expected answers and the oracle. The result "24 of 24 mutants detected" was therefore true by construction. (A mutant is a copy of the correct code with one deliberate change.)

verigate separates three roles so that none of them can stand in for another:

- **Exploration:** humans, scripts or AI agents choose what to test.
- **Judgement:** a deterministic oracle, driven by a pack, decides pass or fail.
- **Decision:** humans approve readiness against frozen evidence.

It also gives you tools to measure how good the oracle and the test suite are.

The toolkit was then generalised for other migrations. The same engine judges three synthetic packs without modification: ISO 20022 credit transfers, fixed-width orders converted to a JSON order API, and a customer API that moves from v1 to v2.

## 2. Architecture

A pack is the only part that knows the domain. The core reads the pack, and your system stays outside: verigate judges recorded **observations**, meaning what your system accepted, rejected and produced.

```mermaid
flowchart LR
    subgraph Pack["Domain pack (JSON, reviewed, signed with the kit)"]
        R[rules] --- D[reference model: derive and reject_when]
        D --- C[staged checks per layer]
        C --- I[input model]
    end
    subgraph Core["verigate core (domain-neutral)"]
        E[engine: layered verdicts]
        X[closed expression language]
        A[XML and JSON adapters, pinned schemas]
        P[derived boundary suite and probe catalogue]
        M[source mutation and output-leaf sensitivity]
        G[readiness, snapshot-bound approval, charter]
    end
    SUT[your system under test] -->|observations| E
    Pack --> E
    Pack --> P
    Agent[agent or script] -->|typed probe requests| P
    P -->|cases| SUT
    E -->|verdicts with rule ids| G
    G -->|Ready / NotReady / Unknown| Human[humans approve]
```

The engine fixes what a verdict means, so it means the same for every pack. A case that could not be fully judged never counts as passed.

| Layer outcome | Case qualification |
| --- | --- |
| Any `Fail` | `Failed` |
| Otherwise any `Error` or `Incomplete` (missing schema, missing observation, oracle defect) | `Incomplete`, never `Passed` |
| Otherwise | `Passed` |

The usual layers are L1 schema, L2 usage rules, L3 semantic invariants, L4 information loss, L5 replay and status, and EXP for acceptance versus rejection. A pack declares its own layer names. The customer API pack, for example, uses SCHEMA, USAGE, MAPPING, LOSS and OUTCOME, and has no replay layer.

## 3. Quick start

You need Python 3.13. Run these commands from this directory. If you prefer [uv](https://docs.astral.sh/uv/), create the environment with `uv venv` and install with `uv pip install` instead.

```bash
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"
pytest -q tests                                       # about a minute, including source mutation
verigate demo                                         # orders: readiness and snapshot-bound approval end to end
verigate demo --domain api                            # customer API: per-tenant settings, hand-authored vs derived suite
verigate derive packs/api_v2 --out /tmp/derived.jsonl
verigate catalog packs/orders_edi --baseline
verigate evaluate --check evidence                    # the committed evidence matches a fresh run
```

The `verigate` commands print JSON. The two demos show the following.

**Orders (`verigate demo`).** Two fictional sellers migrate to Order API v2.

1. A hand-authored suite of 12 cases passes both sellers.
2. The suite derived from the pack has 75 cases and no hand-written expectations. It catches the two defects seeded in seller-west's build: a postal code loses its leading zero, and a total is computed from the first 20 lines only.
3. A fixed sweep of test requests, chosen without AI, finds the same defects. It uses the same typed catalogue that an agent would use.
4. A defect claim without support stays `Unverified`.
5. The wave, which is the group of participants that switch together, is `NotReady`.
6. Approvals apply to a snapshot, a frozen version of the evidence. The approval book refuses an agent, the person who created the snapshot, and any approval on a `NotReady` wave.
7. After the fix, two different humans approve a new snapshot. The old snapshot can no longer be approved.

**Customer API (`verigate demo --domain api`).** Two tenants run with different settings.

- tenant-us runs the correct build and is `Ready`.
- tenant-jp shows the family name first and runs a build with three seeded defects. The 12 hand-authored cases miss them; 7 of the 52 derived cases catch them. tenant-jp is `NotReady`.
- The demo also judges correct output, produced with tenant-jp's settings, against the default settings. The failures show that participant settings are part of the expected value.

**Payments.** The schema layer of the payments pack needs the official XSD. Run `verigate fetch-schema packs/payments_iso20022` to download it and check it against its pinned SHA-256. The file is not redistributed here. Without it, layer L1 is `Incomplete` and no case passes.

## 4. Concepts

This table is for looking up terms. The first rows describe a pack, the middle rows describe how tests are chosen, and the last rows describe how the oracle is measured and how a decision is made.

| Concept | What it is | Where |
| --- | --- | --- |
| Pack | `pack.json`: rules, layers, observation keys, output format, reference model and checks, with optional replay expectations and an optional input model. It contains no code. The [configuration guide](./docs/configuration.md) lists every key | [packs/](./packs/) |
| Participant settings | The pack's `settings` are defaults. You pass each participant's values when judging (`--settings`). They are part of the expected value, so record them with the evidence | `settings` |
| Rule | `rule_id`, layer, severity and reviewed text. Every check and finding cites one. The loader rejects a check that cites an undeclared rule | `rules` |
| Reference model | `reject_when` (rejection codes in priority order) and `derive` (expected output values), both computed from the input | `expectation`, `derive` |
| Golden | Optional hand-written expectations for a case. They override the reference model, and the verdict records any disagreement | e.g. `packs/orders_edi/golden/` |
| Check types | `present`, `all_equal`, `equals`, `decimal_places`, `no_control_chars`, `max_count`, `decimal_equals`, and `preserved`, which finds truncated or altered text and can also detect text moved into another field ("stuffed elsewhere") | [spec.py](./src/verigate/spec.py), [engine.py](./src/verigate/engine.py) |
| Stages | Ordered groups of checks. A stage with `derive: true` computes the reference model first. An error stops the remaining stages, and the affected layers become `Error` | `stages` |
| Expression language | JSON operators (`input`, `param`, `ref`, `out`, `out_all`, `map`, `fn`, ...) over a fixed set of functions. There is no eval and no import, and depth and regular-expression size are bounded | [expr.py](./src/verigate/expr.py) |
| Input model | Typed fields (`text`, `int`, `digits`, `pattern`, `enum`, `date`, `list`) with their limits and the rules they exercise | `inputs` |
| Derived suite | Boundary-value cases for each field: limits, limits ±1, character sets, leading zeros, blank and control characters. The reference model supplies the expectations | [probes.py](./src/verigate/probes.py) |
| Probe catalogue | The only actions an exploring agent may request. A probe is one test request with bounded parameters. A plan with more than 12 probes is refused as a whole | [probes.py](./src/verigate/probes.py) |
| Claim verification | An agent's defect claim is `Verified` only if a case it cites actually failed on that rule | `verify_claims` |
| Mutation adequacy | How many small changes to a correct reference implementation the oracle detects. Each mutant changes one place, on a line that the suite covers. Kills, crashes and survivors are reported separately | [mutation.py](./src/verigate/mutation.py) |
| Leaf sensitivity | Alters each output value (leaf) in turn and lists the ones that no rule constrains | `leaf_sensitivity` |
| Decision side | `assess` and `combine` turn missing, stale, revoked or undetermined evidence into `Unknown`. `ApprovalBook` binds approval to a snapshot, requires a quorum of distinct humans, and withdraws approvals on a hold. `CharterRegistry` and `lint_charter` limit what agents may do | [governance.py](./src/verigate/governance.py) |

## 5. Adding a new domain

The orders and customer API packs were written with the steps below, and neither needed a change to the loader, the expression language or the engine ([VG-PORTABILITY](./evidence/VG-PORTABILITY.json)). [How the bundled packs were made](./docs/bundled-packs.md) records who wrote each one and from what.

If you have not written a pack before, start with the [authoring guide](./docs/authoring.md). It explains where each part of a pack comes from and builds one from a specification. The [verification guide](./docs/verification.md) turns the steps into a checklist with an acceptance criterion for each, using the customer API pack as its example.

1. **Write the rules first.** Write them as reviewed sentences with IDs and layers. If you cannot state a rule, do not write a check for it.
2. **Pin the output schema** (`output.schema.path` and `sha256`). Schema validation is one layer. It must never be the whole oracle.
3. **Write the reference model** from the specification, not from the implementation under test. `reject_when` lists the rejection codes in priority order. `derive` lists every expected output value, computed only from the input.
4. **Write the checks in stages:** usage first, then invariants (`derive: true`), then loss (`derive: true`). Use `preserved` for every free-text field that must not be truncated.
5. **Declare the input model:** a valid base input, plus typed fields with limits.
6. **Run `verigate validate`, then `verigate derive`,** and run the derived suite against the reference build. If a derived case does not pass on the build you believe is correct, you have found a *specification question*. Decide it with the rule owner. Do not delete the case.
7. **Record observations from your system and run `verigate judge`.** Write one `{"case_id", "observation"}` line for each case. An observation holds the outcome of each step (`accepted`, rejection reason and produced artefact). Replay cases also need a ledger and statuses. A case that was never observed counts as `Incomplete`.
8. **Measure the oracle.** Run `run_mutation` on a correct reference implementation with your suite. Classify every survivor as equivalent, unexercised boundary, unspecified behaviour or unobserved output. Then run `leaf_sensitivity` on one accepted message.
9. **Judge each participant with its own settings,** and record them next to the pack version.
10. **Connect the decision side.** Turn suite results into `Evidence`, and make "the run finished" a requirement of its own. `assess` notices missing evidence only if you told it to require that evidence ([how that failed once](./docs/white-paper.md#2-every-required-test-passed-the-run-did-not-finish-and-the-approval-went-through)). Assess readiness for each participant, freeze a snapshot, and let only distinct humans approve it.

## 6. Using it with AI agents

Give the agent the probe catalogue. Do not give it the oracle or the golden files. It needs two tools: `run_probes`, executed through a `ProbeSession`, and `finish`, whose claims are checked by `verify_claims`.

The testing agent in the case study worked this way. It was built with the Copilot SDK and used `verify_claims` and `defect_signatures` from verigate. It could not change the oracle, the mandatory suite or the budget.

Always compare the agent with two baselines under the same budget: the fixed `baseline_plans` sweep **and** the derived suite. In the case study, the derived suite found all four hidden-defect builds without AI ([EV-DERIVED](./evidence/case-study/EV-DERIVED.json)). An agent adds value only if it improves on that result; improving on no testing at all proves little.

## 7. Evidence

All results come from synthetic data. The [evidence README](./evidence/README.md) gives the methods, details and limitations. "Regenerated" results can be reproduced here with `verigate evaluate`. "Frozen" results are copies from the case study and need its host system to reproduce.

| Evidence | Kind | Result |
| --- | --- | --- |
| [VG-DERIVED](./evidence/VG-DERIVED.json) | regenerated (`verigate evaluate`) | Orders and customer API: the hand-authored suites miss every seeded defect, and the derived suites catch all of them (3 of 75 and 7 of 52 cases fail on the seeded builds). Every derived case passes on the reference builds |
| [VG-MUTATION](./evidence/VG-MUTATION.json) | regenerated | Share of source mutants the oracle detects (kill rate): orders 0.585 (hand-authored) to 0.908 (both suites), customer API 0.500 to 0.878. Survivors are listed for triage |
| [VG-PORTABILITY](./evidence/VG-PORTABILITY.json) | regenerated | One core judges three packs: XML and JSON, different layer names and observation keys, with and without replay. The packs contain no Python |
| [EV-PARITY](./evidence/case-study/EV-PARITY.json) | case study (frozen) | The declarative oracle reproduces all 7,481 verdicts (42 groups) of the hand-written payment-rail oracle it replaced |
| [EV-DERIVED](./evidence/case-study/EV-DERIVED.json) | case study (frozen) | Payments builds with hidden defects: the mandatory 200-case suite detects 1/4, and the derived 85-case suite 4/4. Six derived cases also do not pass on the reference builds; they are specification questions |
| [EV-MUTATION](./evidence/case-study/EV-MUTATION.json) | case study (frozen) | Payments kill rate: 0.573 (mandatory), 0.682 (+ probe sweep), 0.718 (+ derived), 0.745 (all) |

## 8. Known constraints

- **Synthetic data only.** All three packs and both example systems are fabricated. DemoProfile v1, the payments pack, is not CBPR+ or the usage guideline of any payment rail. The orders format is not an EDI standard.
- **The results are not blind.** The author wrote the input models after the seeded and hidden defects were known, and wrote all three packs. No third party has yet added a pack without help.
- **A shared misreading goes undetected.** If the reference model and the system misread the specification in the same way, the oracle agrees with both. Golden expectations written by someone else, and cases derived from the specification, reduce this risk but do not remove it.
- **The expression language is limited.** Logic that the fixed functions cannot express needs a reviewed addition to the core. It cannot be added as code in a pack.
- **The set of mutation operators is small.** Equivalent mutants are not removed automatically, so a kill rate below 1 is not a gap in itself. Mutants run in-process without a timeout; mutate only your own reference implementation.
- **You supply the test environment.** verigate judges observations. Your host runs the system under test, simulates the systems around it (twins, such as a rail or an order API) and injects faults.

## 9. When not to use it

- **A schema and a handful of contract tests already cover what can go wrong.** A pack would only add work.
- **Nobody owns the rules.** Derived cases raise specification questions, and without an owner nobody can answer them.
- **The expected behaviour cannot be computed from the input,** for example because it depends on external state. First model that state as part of the observation, or use golden expectations.
- **You want to judge free text, summaries or the quality of other AI output.** This is a deterministic oracle for structured outputs.

## 10. Layout

```text
.
├── pyproject.toml                    # distribution "verigate"; depends on lxml and jsonschema only ("test" extra: pytest)
├── src/verigate/                     # core (domain-neutral) + cli.py
│   └── examples/                     # synthetic example systems (orders, customer API), demos and `verigate evaluate`
├── packs/payments_iso20022/          # DemoProfile v1: ISO 20022 pacs.008 (XML), from the case study
├── packs/orders_edi/                 # fixed-width orders to Order API v2 (JSON): pack, schema, hand cases, golden
├── packs/api_v2/                     # Customer API v1 to v2 (JSON): pack, schema, hand cases; no replay, no golden
├── docs/                             # white paper, authoring, configuration and verification guides, bundled-pack origins
├── evidence/                         # VG-*.json (regenerated) and case-study/ (frozen copies with provenance)
└── tests/                            # engine, probes, mutation, governance, CLI, guides, self-containment
```

## 11. Relationship to the case study

This directory is self-contained. It has its own code, packs, tests, documents and evidence, and it runs without anything outside it.

verigate was built inside the repository of the case study. In that study, a fictional consortium of regional banks verifies a payment-rail migration with agents, a deterministic oracle and human approval. The case-study system uses verigate as a library, and verigate never imports that system. Tests in this directory enforce the boundary:

- No module under `src/` imports a host system or assumes a parent directory.
- Every Markdown link resolves inside this directory.
- The toolkit's own evidence is regenerated and checked here (`verigate evaluate --check evidence`). Measurements that need the case-study system are frozen copies, and their digests are checked ([evidence README](./evidence/README.md#case-study-evidence-frozen)).

In the source repository, a CI job copies only this directory into an empty location and installs it with the locked dependency versions. It then runs the tests, both demos and the evidence check there.

To publish this directory as its own repository, split it with its history (`git subtree split --prefix accelerator`) and add a lock file of your own.
