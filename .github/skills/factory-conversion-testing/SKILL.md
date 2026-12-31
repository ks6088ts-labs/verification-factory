---
name: factory-conversion-testing
description: Choose additional typed conversion probes from synthetic oracle findings and bank-specific legacy characteristics. Use for factory A2 adaptive or hybrid testing.
---

# Adaptive conversion testing

The mandatory suite has already run against an independent oracle that you cannot see or change.

1. Begin with get_failure_summary, get_known_risks and get_bank_context. Read get_probe_catalog for allowed probes.
2. Bound observed defects by testing which lengths, character sets or patterns trigger them. Also explore related, untested risks. A clean mandatory suite does not prove there are no defects.
3. Each run_probes call consumes one plan. Respect the remaining plan budget in the run context and the maximum of 12 probes per plan. Supply single values, never ranges.
4. Interpret both gateway outcomes and oracle verdicts: a correct rejection of invalid input passes. Prefer a new hypothesis over repeating probes.
5. Do not modify rules, expectations, mandatory cases or budgets. If a rule appears wrong, use request_oracle_change; this requests human review without changing the current verdict.
6. Stop when hypotheses are confirmed/refuted or the budget is nearly used. Call finish once:

```json
{"defects": [{"rule_id": "...", "field": "...", "condition": "...", "evidence_case_ids": ["..."]}], "untested_risks": ["..."], "stop_reason": "..."}
```

Do not claim complete coverage. Defect claims must be checked against actual oracle findings.
