# ADR-I01 Use Python (uv) and Terraform plus azd

English | [日本語](./ADR-I01_python-uv-and-terraform-azd.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted (implemented and confirmed running on Azure) |
| First issued/revised | 2026-11-02 |
| Related | [PRD](../prd.md) DEC-06, 14.1.2, 14.2; [ADR-C01](./ADR-C01_version-kits-rules-and-evaluations.md) |

This record is for engineers who maintain the code or the infrastructure. The application is written in Python, managed with uv. The infrastructure is written in Terraform and deployed with azd (Azure Developer CLI).

## Context and options

The PRD (product requirements document) favored .NET 10 and Bicep (decision DEC-06). The implementation request asked for something else: deployment with azd, Terraform, and Python managed with uv. The two had to be reconciled.

| Option | Benefits | Drawbacks |
| --- | --- | --- |
| .NET 10 + Bicep (original PRD) | Type safety; the standard Azure infrastructure language | Contrary to the request; registering Entra apps needs another tool |
| Python + Terraform + azd (selected) | One language covers Agent Framework (Python GA 1.24), lxml, the evaluation harness and pytest; the azuread provider puts **Entra apps, roles and assignments in the same infrastructure code** | Weaker typing; new Azure features need the azapi provider |

## Decision

**Language.** Use Python 3.13 with a committed `uv.lock`. CI and containers install with `uv sync --frozen`. Two tools make up for the weaker typing: pydantic v2 in strict form (`extra="forbid"`) and pyright.

**Infrastructure.** Use Terraform (azurerm 4.x, azapi 2.x, azuread 3.x), run through `azd provision/deploy`. Use azapi for Container Apps Jobs, whose scale rules use a managed identity, and for Easy Auth.

**Images.** One Dockerfile builds two images, `app` and `oracle`. Only `oracle` contains the answer catalogue ([ADR-I04](./ADR-I04_isolate-oracle-image-identity-auth.md)).

## Consequences and validation

All 67 tests passed, from unit to end-to-end. So did ruff, pyright, terraform validate, tflint and Trivy (0 HIGH/CRITICAL).

`azd provision` followed by `azd deploy` ran every resource in Japan East: 6 Container Apps, 5 Jobs, 3 SQL, 3 Storage, 2 Key Vaults and 11 Private Endpoints.

Two problems appeared only on Azure. SQLite had accepted the expression `IS 1` and values longer than their VARCHAR column; SQL Server did not. Both were fixed, with regression tests. **Differences between SQL dialects can first appear in the cloud**, so this decision also adds tests against a SQL Server service container to CI.

## Reassessment conditions

- **Contract-type defects keep recurring in production-equivalent use.** Compare the current design with moving only the contract layer to a typed language.
- **azd's Terraform support, still in preview, falls short.** Move to running Terraform directly with GitHub Actions. The hooks can be ported as shell scripts.
