# Verifying a new domain with verigate

English | [日本語](./verification.ja.md)

This guide is a procedure for anyone who has a finished pack and has to decide whether its results can be trusted. It answers three questions:

- Can the toolkit judge your domain without changes to its engine?
- Are your oracle (the pack and the engine that judge pass or fail) and your test suites good enough to find real defects?
- Does an AI agent find more than the test cases derived from the specification already do?

Follow the steps in order. Each one says what it is for, which commands to run and what you should see. It ends with an acceptance criterion ("accept when") and the record to keep. The [acceptance summary](#acceptance-summary) at the end works as a checklist.

The worked example is the bundled synthetic Customer API pack, [packs/api_v2](../packs/api_v2/pack.json), and its example system. The system has a correct build, `v2-1.0`, and a build with three seeded defects, `v2-0.9`. Replace the pack with yours, and the example system with your own test runner. Keys and commands are explained in the [configuration guide](./configuration.md).

Run everything from the toolkit's root directory, with `$OUT` set to a temporary directory. The toolkit's tests run every `verigate` command and every Python block in this guide in the same way.

## 0. Prerequisites

- **The toolkit.** You need Python 3.13 and the toolkit installed: `pip install -e ".[test]"` from the toolkit's root directory (or the equivalent `uv pip install`).
- **Agreed rules.** They are written as sentences with IDs and agreed with a named **rule owner**. Step 2 raises questions about the specification, and only a rule owner can answer them. If you have no rule owner, do not start.
- **A pack that encodes those rules.** If you do not have one yet, write it with the [authoring guide](./authoring.md) first.
- **Two builds of your system.** The **reference build** is the one you believe is correct. The **candidate build** is the one you want to verify. Both run in your environment; verigate only judges what they produced.

## 1. Validate the pack

First make sure that verigate can load the pack.

```bash
verigate validate packs/api_v2
```

The command should print `"valid": true`. The loader has then already checked that every check cites a declared rule and that the pack contains no unknown keys.

**Accept when** the pack is valid.

**Record** `pack_id`, `version` and `sha256` from the output. They identify the rules behind every later result.

## 2. Derive the boundary suite and run it on the reference build

This step tests the pack and the specification before you test the candidate. verigate derives cases at the limits of every input field, and the build you believe is correct has to pass them.

```bash
verigate derive packs/api_v2 --out "$OUT/derived.jsonl"
verigate simulate api --build v2-1.0 --cases "$OUT/derived.jsonl" --out "$OUT/reference-derived.jsonl"
verigate judge packs/api_v2 --cases "$OUT/derived.jsonl" --observations "$OUT/reference-derived.jsonl" --out "$OUT/reference-verdicts.jsonl"
```

In the example, all 52 derived cases pass, so the summary shows only `Passed`.

In your domain, some cases may fail. Each one is either a defect in the reference build or a specification question, meaning that the specification does not define the behaviour at that edge. Take each case to the rule owner. In the payment-rail case study, six derived cases did not pass, and each became a question. Never delete a derived case to make the suite pass.

**Accept when** every derived case passes on the reference build, *or* every case that does not pass has been taken to the rule owner and classified as a defect or a question.

**Record** the questions and the rule owner's answers. An answer usually becomes a new rule or a new rejection code in the next pack version.

## 3. Compare the hand-authored and derived suites on the candidate build

Now judge the build you want to verify, once with the hand-authored cases and once with the derived ones. The comparison also shows what your hand-authored cases cannot see.

```bash
verigate simulate api --build v2-0.9 --cases packs/api_v2/cases.jsonl --out "$OUT/candidate-hand.jsonl"
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/candidate-hand.jsonl"
verigate simulate api --build v2-0.9 --cases "$OUT/derived.jsonl" --out "$OUT/candidate-derived.jsonl"
verigate judge packs/api_v2 --cases "$OUT/derived.jsonl" --observations "$OUT/candidate-derived.jsonl"  # exit 1: seeded defects found
```

In the example, the 12 hand-authored cases all pass, although the build is defective. The derived suite fails 7 cases, on three rules. That is why the last command ends with exit code 1.

**Accept when** the candidate build passes both suites. Until then it is not ready, whatever the hand-authored suite says.

**Record** the failing rule IDs and fields. Together they form a *defect signature*. Signatures are deterministic and do not depend on who or what chose the cases, so you can compare them between runs.

## 4. Judge every participant with its own settings

A correct build can fail because the test used the wrong expectation. This step shows how that looks, so that you can recognise it before you report a product defect.

The example is a tenant that shows the family name first. The first command records what the correct build returns for this tenant. The other two judge **the same observation file** twice: first with the tenant's settings, then with the pack's defaults.

```bash
verigate simulate api --build v2-1.0 --settings '{"name_order": "family_given"}' --cases packs/api_v2/cases.jsonl --out "$OUT/tenant-jp.jsonl"
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl" --settings '{"name_order": "family_given"}'
verigate judge packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl"  # exit 1: wrong settings for this tenant
```

Look at case `A001`. The response contains `Sato Hana`, which is correct for this tenant. The first judgement expects that order. The second expects `Hana Sato`, because it uses the default settings.

| Judgement | Settings | Result | Exit code |
| --- | --- | --- | --- |
| First | the tenant's own | 12 passed | **0** |
| Second | the pack's defaults | 8 failed, 4 passed | **1** |

The system's output did not change between the two judgements. Only the expectation did. The second judgement is a negative control: it is meant to fail. If you see a pattern like this in your own domain, investigate the test setup before filing a product defect.

**Accept when** each participant's evidence was judged with that participant's recorded settings.

**Record** the settings next to the pack version.

## 5. Measure the oracle and suite with mutants nobody chose

Seeded defects are chosen by people, who may already know what the tests look for. Source mutation avoids that. A tool makes many small changes to correct code, one at a time, and counts how many the oracle detects. Each changed copy is a *mutant*. A mutant that no case detects is a *survivor*.

You need a correct reference implementation in Python that you can import. Each mutant changes one operator or constant, and only on lines that your suite executes.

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

In the example, the script prints a kill rate of 0.878 (the share of mutants the oracle detects, leaving out those that crash) and lists six survivors. Read every survivor and put it in one of four classes:

| Class | Action |
| --- | --- |
| Equivalent in the reachable input space | none |
| Unexercised boundary | add a field or limit to the input model, then re-derive |
| Unspecified behaviour | a specification question for the rule owner |
| Unobserved output or observation contract | decide whether a rule should constrain it |

A kill rate below 1 is not a failure by itself. In the example, five of the six survivors are equivalent: they behave the same for every input that can reach them. A survivor that you cannot explain is a failure.

Run the hand-authored suite alone as well. In the example, it reaches a rate of 0.500, and adding the derived suite raises it to 0.878. If the derived suite does not raise the rate in your domain, your input model is probably too thin.

**Accept when** every survivor has been read, put in a class and given the action for that class.

**Record** the kill rates and the triage table.

## 6. List what no rule looks at

A field that no rule constrains can be wrong without any case failing. This command finds such fields. It changes each leaf (each single value) of one accepted output in turn and lists the leaves whose change still passes. It uses the observation file from step 4.

```bash
verigate leaves packs/api_v2 --cases packs/api_v2/cases.jsonl --observations "$OUT/tenant-jp.jsonl" --case-id A005 --settings '{"name_order": "family_given"}'
```

In the example, all 10 leaves are constrained and the `unconstrained` list is empty.

**Accept when** the list is empty or each entry is justified (for example, a generated timestamp).

**Record** the justification.

## 7. Freeze verdict parity before you change the oracle

Do this step when you replace an existing oracle, edit a pack or upgrade the toolkit. A change to the oracle can alter verdicts that nobody meant to change. To notice this, freeze the verdicts of the current oracle on a broad set of cases, then require the changed oracle to reproduce them.

The code below continues from step 5. It turns all verdicts into one digest. Store the digest and make the comparison a test.

```python
import hashlib
import json


def digest(oracle, cases, observations):
    lines = [json.dumps(oracle.evaluate(c, observations[c["case_id"]]), sort_keys=True, ensure_ascii=False) for c in cases]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


observations = {c["case_id"]: api_upgrade.execute_case(c, "v2-1.0") for c in cases}
frozen = digest(oracle, cases, observations)
changed = Oracle(load_pack("packs/api_v2"))  # in practice: the new pack version or toolkit release
assert digest(changed, cases, observations) == frozen, "verdicts changed: review every changed group before accepting"
```

If the digests are equal, the block prints nothing. If they differ, the assertion stops it.

**Accept when** the digests are equal, or every changed verdict is explained by an intended rule change that has its own new evidence. Never refresh a frozen digest just to make a test pass.

**Record** the frozen digest.

In the case study, the declarative engine reproduced all 7,481 verdicts of the hand-written oracle before it replaced it.

## 8. Check that the domain needed no engine change

The toolkit claims that its engine is domain-neutral. A pack that needs changes to the core would prove that claim wrong, so check it for every new domain:

1. The pack directory contains only data: `pack.json`, schemas, JSON Lines cases and golden files.
2. No file of the judging core changed. These are `spec.py`, `expr.py`, `engine.py`, `adapters/` and `probes.py` under `src/verigate/`. Run `git diff --stat` on them against the release you started from; the output should be empty.
3. Anything else you had to change (an example system, a helper, a new function) is recorded as a finding, with the reason.

**Accept when** points 1 and 2 hold. Otherwise the change goes through review like any core change, with tests.

**Record** the findings from point 3.

The Customer API pack met points 1 and 2. It also exposed one hard-coded observation key in the output-leaf helper, which is recorded in the [white paper](./white-paper.md#appendix-c-how-the-toolkit-works).

Then ask someone who did not write the engine to repeat steps 1–8 on another domain. That is the real test of portability, and this toolkit has not yet passed it.

## 9. Compare an AI agent with the baselines, under the same budget

This step applies when an AI agent chooses some of your tests. The question is whether it finds anything that simpler methods miss. Compare it with two baselines that use no AI:

- the **fixed sweep**, a set list of probes (test requests) that never changes;
- the **derived suite** from step 2.

Give the agent the probe catalogue, which lists the probes it may request. Never give it the oracle or the golden files. This command prints the catalogue and the plans of the fixed sweep:

```bash
verigate catalog packs/api_v2 --baseline
```

The next block runs the fixed sweep on the defective build and checks one defect claim. It also continues from step 5. Run your agent through the same `ProbeSession`, with the same `max_plans`.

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

In the example, the last line printed is `['Verified']`. `verify_claims` marks a claim as `Verified` only if a case it cites actually failed on the rule it names. Otherwise the claim stays `Unverified`.

**Accept when** the agent's verified findings exceed what the fixed sweep and the derived suite find with the same plan budget, or its value is shown elsewhere (for example, better input models or explanations). An agent that cannot beat derivation should not be presented as finding defects.

**Record** the budget, the results of all three, and any `Unverified` claims.

## 10. Hand over evidence for a human decision

The earlier steps produce evidence. People decide what to do with it. For each participant, record:

- `pack_id`, `version` and the pack's SHA-256;
- the settings and the toolkit version;
- the summaries of the suites;
- the triage tables;
- the answers to specification questions.

Readiness is `Ready` only when every required piece of evidence is present, fresh, intact and passed. Anything missing is `Unknown`.

A human then approves a frozen snapshot of that evidence. Agents cannot approve it, and neither can the person who created the snapshot. To see this decision side end to end, run `verigate demo`, which uses the orders pack.

## Acceptance summary

| Step | Accept when | Record |
| --- | --- | --- |
| 1 Validate | the pack is valid | pack id, version, SHA-256 |
| 2 Reference build | derived cases pass, or each failure is a classified question | questions and answers |
| 3 Candidate build | both suites pass | defect signatures |
| 4 Participants | each judged with its own settings | settings |
| 5 Mutation | every survivor triaged | kill rates, triage table |
| 6 Leaves | no unjustified unconstrained leaf | justifications |
| 7 Parity | digest unchanged, or every change explained | frozen digest |
| 8 Generality | no core change, data-only pack | findings |
| 9 AI | verified value beyond both baselines at the same budget | budget and results |
| 10 Decision | evidence complete and fresh | snapshot and approvals |
