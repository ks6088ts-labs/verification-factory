# ADR-E02 Design per-bank boundaries; demonstrate production tenant isolation separately

English | [日本語](./ADR-E02_per-bank-boundaries.ja.md)

| Item | Value |
| --- | --- |
| Status | Bank isolation adopted; actual country and production stamps undecided |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

One bank must not be able to reach another bank's data. Three layouts were compared: everything at the centre, domestic PaaS for each bank, and an edge installation at each bank. Domestic PaaS is a candidate, but it still has to be checked against the country of use, the places where data is processed and the operator.

## Decision

The MVP has two fictional banks in one tenant. Even there, each bank has its own identities, databases, Blob storage and API scopes.

Separate tenants or subscriptions for production are verified later, in user story US-22 of the PRD. Japan East, ARC, a number of D8s instances and APIM are not defaults for every bank.

## Consequences and validation

Bank-A must be refused when it tries to use Bank-B's APIs, storage, search or exports.

Some parts are still shared. Measure how failures and load affect the shared SQL server, the model quota and the central APIs. Being able to add a bank through infrastructure as code does not prove that performance scales linearly.

## Reassessment and sources

Reassess when a country, a bank, load or a requirement to work while disconnected is added.

Sources: [PRD 14.1/14.2](../prd.md), [Q02](../research/Q02_sovereign_hybrid.md).
