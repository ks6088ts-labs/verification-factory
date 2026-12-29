---
description: "Use when changing factory application code, tests, generated kits, evaluation, Terraform or deployment. Preserves synthetic-only data, independent oracle and deterministic safety boundaries."
applyTo: "**/*.py,infra/**,kit/**,golden/**,banks/**,synthetic/**,accelerator/**,Dockerfile,azure.yaml,.github/workflows/**,scripts/**"
---

# Migration & resilience verification factory (instructions for Copilot and contributors)

- **Synthetic data only.** Never paste real customer data, real payment messages, bank source code or production logs
  into prompts, issues, tests or fixtures. Generate data with `tools/gen_kit.py` (ADR-C02).
- **Oracle independence.** Code under `src/factory/oracle/` must not import `factory.sut` or agent modules. Expectations
  live in `golden/` (oracle image only) and are produced by `tools/gen_kit.py`; do not hand-edit them.
- **Oracle rules are data (ADR-I11).** DemoProfile v1 lives in `accelerator/packs/payments_iso20022/pack.json`;
  `tools/gen_kit.py` copies it to `kit/rules/demo-profile-v1.json`. The domain-neutral `verigate` core under
  `accelerator/src/verigate/` must not import `factory` or any domain, and packs contain no code. A rule change is a new
  pack version with new evidence; never refresh `tests/fixtures/oracle_parity.json` just to make a test pass.
- **Self-contained accelerator (ADR-I12).** Nothing under `accelerator/` may import `factory` or `tools`, hard-code a
  parent path or link outside `accelerator/`; its documents carry no host-project wording. Regenerate its
  evidence with `uv run --frozen verigate evaluate --out accelerator/evidence` after changing its core, a pack or an
  example system; refresh `accelerator/evidence/case-study/` only with `tools/accelerator_eval.py --sync-case-study`.
  `make accelerator-standalone` must pass.
- **LLMs never decide pass/fail, approvals or alerts.** Agents may only call typed tools; add capabilities as catalogue
  entries (`kit/probes/catalog.json`), never as free-form code execution.
- **No production path.** Do not add endpoints, tools or credentials that could switch, roll back or inject faults into a
  real payment system. Drills run only against `sim-*` environments under a SimPermit.
- **Unknown is not normal.** Missing, suppressed or stale data must surface as `Unknown`/`Incomplete`, never as 0 or Pass.
- **Logs.** Use `factory.obs.event(...)` with scalar properties; never log prompts, model output text or raw XML.
- **Generated assets.** Regenerate `kit/cases/`, `golden/` and `banks/` with `uv run python tools/gen_kit.py`; CI checks
  reproducibility. Never copy `golden/` into the app image: it belongs only in the separate oracle image.
- **Cloud verification runs.** Write Azure verification output into `docs/evidence/runs/<YYYYMMDDTHHMMSSZ>-<azd env>/`
  created by `scripts/evidence_run.py new`. Runs are git-ignored: never commit them, never overwrite or edit their files,
  and commit only results explicitly promoted to `docs/evidence/azure/`.
- **ISO schemas.** Fetch pinned, SHA-256-verified schemas with `uv run factory kit fetch-schemas`; do not redistribute
  the downloaded ISO 20022 schemas in source or release archives.
- **Deployment.** Preserve both Docker targets and azd signing hooks. Keep secrets and local `.azure/` state out of git.
- **Validate before a PR:** run `make ci-test` (plus `make iac` for Terraform and `make ci-lint` for workflows, scripts
  and the Dockerfile); see [CONTRIBUTING.md](../../CONTRIBUTING.md) and [CI](../workflows/ci.yml). This includes formatting,
  generated-kit reproducibility and the coverage floor, not only tests. Never lower the coverage floor or skip a check.
