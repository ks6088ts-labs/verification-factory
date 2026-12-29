# ADR-I09 Isolate drills and candidate-converter execution in Azure Container Apps sandboxes (opt-in, preview)

English | [日本語](./ADR-I09_aca-sandboxes-for-drills-and-candidates.ja.md)

| Item | Value |
| --- | --- |
| Status | Conditional extension; implemented locally as opt-in (`DRILL_HOST=aca-sandbox`, off by default); preview service; not deployed to Azure |
| First issued/revised | 2026-11-07 |
| Related | PRD US-10, US-11, 14.1.6, 14.4, HG-AUTH; [ADR-I02](./ADR-I02_sql-persisted-state-graph-and-role-agents.md), [ADR-I05](./ADR-I05_keys-and-trust-under-enforced-private-networking.md), [ADR-I08](./ADR-I08_in-bank-foundry-hosted-agents.md) |

This record is for engineers who decide where drills and untrusted converter code run. As an option, each drill and each batch of conversion cases can run in a disposable sandbox with no network access. The worker still checks permission, judges results and records evidence that the sandbox was removed. The sandbox service is a preview. The option is off by default and has not been deployed to Azure.

## Context and options

Two activities need stronger isolation than they have today:

- **Drills.** Agent A3 injects faults that it chooses itself, within a SimPermit, a drill permit issued by a person. Its autonomy level is L3, “only in simulation”.
- **Conversion tests.** Agent A2 runs a candidate converter, which is untrusted code, on hundreds of cases.

Both run inside the worker, next to the state database, the signing key and the network. The “simulation” is only a `sim-*` label and a flag in SQL that marks a dirty environment. Nothing proves that cleanup took place.

Azure Container Apps (ACA) Sandboxes (`Microsoft.App/sandboxGroups`, preview, API `2026-07-01`) offer isolated sandboxes from OCI images that start in less than a second. Outbound traffic is inspected and denied by default, with rules per host and an audit of denials. The service also provides snapshots and deletion.

| Option | Decision |
| --- | --- |
| Twin (simulated gateways) and converter in process (status quo) | Default: deterministic, measured, and no dependency on a preview |
| Container Apps dynamic sessions | Not chosen: the pool manages the lifecycle, and there is no outbound policy or audit per sandbox |
| One Container Apps job per drill | Possible, but outbound traffic is controlled only per subnet and the start is slower |
| Foundry hosted agent sandboxes | Not a fit: they run agent code, and A3 stays with the worker that checks the permit (ADR-I08) |
| **ACA sandboxes per drill and converter batch (selected, opt-in)** | A disposable boundary that denies all outbound traffic and gives evidence of cleanup |

## Decision

The [shared invariants](./README.md#shared-invariants) apply. The worker checks the SimPermit, its revocation and the dirty flag before a sandbox exists. The oracle judges in the worker.

**Boundary.** `factory.sandbox` offers two implementations. `LocalBoundary` is the default and runs in process. `AcaSandboxBoundary` is used with `DRILL_HOST=aca-sandbox`. For each drill or batch, it starts a new sandbox from a pinned image, runs `factory sim drill` or `factory sim run-cases`, reads JSON from stdout and deletes the sandbox. The mandatory suite is one batch, and so is each adaptive plan.

**Sandbox settings.** Each sandbox uses `default_action=Deny` and `traffic_inspection=Full`. It has no allow rules, identity, secrets or volumes, and it is labelled. The scenario is checked against the catalogue, and arguments are passed with `shlex`.

**Cross-checks.** The deterministic twin also computes each drill in the worker. If the two results differ, the drill fails (`BOUNDARY_RESULT_MISMATCH`). Observations from the converter must match the cases in number and shape.

**Fail closed.**

- If a sandbox cannot be created or fails, the drill counts as not executed (`SandboxUnavailable`, outcome Incomplete), or the suite is Incomplete. It never counts as a pass.
- If a sandbox cannot be deleted, the environment is marked dirty. Drills are blocked until the resilience lead confirms the cleanup.

**Evidence for each drill.** The record contains the sandbox ID, the disk image, the SHA-256 of the outbound policy, the number of denied outbound requests and the result of the cleanup (`deleted` or `delete_failed`).

**Infrastructure (opt-in).**

- Each bank has its own sandbox group. Only that bank's worker has `Container Apps SandboxGroup Data Owner`.
- The disk image is built from the digest of the app image. If it is missing, the preflight check blocks the run ([deployment guide](../../infra/DEPLOY.md#53-opt-in-follow-up-steps)).
- The preview SDK `azure-containerapps-sandbox` is an optional `sandbox` extra (`FACTORY_EXTRAS=sandbox`). The default image and CI do not include it.

## Consequences and validation

[test_sandbox](../../tests/test_sandbox.py) uses a fake backend and the real `factory sim` CLI. It covers these points:

- Qualifications and failure counts equal those of an in-process run.
- The image is pinned, all outbound traffic is denied and the sandbox is deleted.
- The permit is checked first.
- An outage gives Incomplete, and a dirty environment blocks drills.
- Tampering is detected, and unknown scenarios are rejected.

The existing tests for permits, revocation and dirty environments pass unchanged.

**Benefits.** The boundary is real and isolated from the network. Cleanup leaves evidence. Untrusted code stays away from keys and state.

**Burdens.**

- The service and the SDK are previews.
- Each drill or batch needs its own sandbox. Its latency and cost have not been measured.
- The worker must reach `management.<region>.azuredevcompute.io`. NSG service tags do not cover this address, so a firewall that supports FQDNs or a documented exception is needed.

**Unproven on Azure.** Availability in the region, latency, cost and quota. The location of the data-plane metadata is also unproven, so HG-RES, the domestic-processing gate, is Unknown.

## Reassessment and sources

- **Making it the default.** Three conditions must hold: the service is generally available in the bank's region, the location of the data plane meets HG-RES, and an Azure run gives equal results at acceptable latency and cost.
- **The twin later needs external rail interfaces.** Add narrow allow rules, and never open the default.

Sources (checked 2026-11-07):

- [Azure Container Apps Sandboxes overview](https://learn.microsoft.com/azure/container-apps/sandboxes-overview)
- [Egress policies](https://learn.microsoft.com/azure/container-apps/sandboxes-egress-policies)
- [Get started](https://learn.microsoft.com/azure/container-apps/sandboxes-get-started)
- [Microsoft.App/sandboxGroups template reference](https://learn.microsoft.com/azure/templates/microsoft.app/sandboxgroups)
- SDK `azure-containerapps-sandbox` 0.1.0b4 (preview, inspected locally)
