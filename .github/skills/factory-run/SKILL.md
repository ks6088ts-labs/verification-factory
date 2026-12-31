---
name: factory-run
description: Inspect factory Agent profiles and request or observe formal synthetic verification runs. Use when explicitly asked to run the migration-resilience factory from an IDE or Copilot CLI, not to deploy Azure resources or approve evidence.
---

# Use the shared factory harness

1. Call validate_harness and report the bound bank, company profile and bundle digest. Configuration inspection does not prove API authentication or a successful run.
2. Start a run only when the user requests it. Obtain the desired gateway build, AI mode, an existing SimPermit when available and an idempotency key. Never create or approve a permit.
3. Call start_run with the structured request. Reuse the same idempotency key when retrying the same request; do not retry errors by changing the key.
4. Report the returned run identifier. Use get_run to observe progress, keeping execution status separate from qualification.
5. When evidence exists, use get_evidence. Report integrity verification and human review status separately.
6. Surface authentication, scope, configuration, runtime and budget failures explicitly. Missing or incomplete information stays Unknown/Incomplete.

Only the shared SDK runner executes formal A1-A5 work. Native IDE discussions are drafts, not signed evidence, approvals or measurements. Do not issue production actions, change expectations, suppress alerts or claim an Azure deployment from a local run.
