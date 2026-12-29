# Security policy

English | [日本語](./SECURITY.ja.md)

## Reporting vulnerabilities

If you find a vulnerability, do not disclose it in a public issue, pull request or discussion. Contact the maintainer ([@ks 6088 ts](https://github.com/ks6088ts)) privately. For a public repository, GitHub's [private vulnerability reporting](https://docs.github.com/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability) is available.

Include:

- Affected files, endpoints or Azure resources, and the relevant commit.
- Reproduction steps using only synthetic data.
- Expected impact (such as cross-bank isolation, approval segregation of duties, evidence integrity or in-country processing).

## Scope

| Category | Examples |
| --- | --- |
| In scope | The `src/factory/` application, Terraform under `infra/`, `.github/workflows/`, `Dockerfile`, `scripts/azd/` |
| Out of scope | Synthetic data contents themselves, demo development login (the local-only `factory dev` feature), vulnerabilities in dependency packages themselves (report upstream) |

## Assumptions

- This repository handles **synthetic data only**. Do not include real banks, customers, payment messages or production logs in a report.
- The design has no production payment path, credentials, or means of executing cutover/rollback. A problem that could create such a path is treated as high severity.
- Dependabot continuously updates dependencies, GitHub Actions and Git hooks after a cooldown. CodeQL (Python and workflows) and Trivy check code, IaC and images; pip-audit checks locked dependencies; gitleaks checks the full Git history for secrets; zizmor audits workflows. The scans run on every pull request and weekly.
