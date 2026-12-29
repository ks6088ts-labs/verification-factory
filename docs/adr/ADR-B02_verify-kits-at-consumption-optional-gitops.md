# ADR-B02 Verify kits at consumption; use GitOps where the execution platform needs it

English | [日本語](./ADR-B02_verify-kits-at-consumption-optional-gitops.ja.md)

| Item | Value |
| --- | --- |
| Status | Consumer verification adopted; GitOps is a conditional extension |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

Every bank has to receive the same test kit and be able to trust it. Three ways of distributing it were compared: the centre pushes it to the banks, each bank pulls it, or a pinned version is installed automatically or by a person.

How a kit is delivered and how its signature is verified are two separate decisions.

## Decision

Each bank retrieves the version it has approved and verifies it before use. The alliance does not get broad write access to any bank.

GitOps is not a reason to add Kubernetes to the MVP. Where a bank's environment does require AKS or Arc, compare Flux with its alternatives there.

## Consequences and validation

At the point of use, the bank checks the kit's digest, issuer, workflow and permitted version. Tests cover these cases:

- a kit without a signature;
- a kit that has been tampered with;
- a valid signature from an issuer that is not permitted;
- an old version;
- a situation in which revocation information cannot be checked.

A mechanism that only audits does not stop anything from running, so it must not be described as refusing execution.

## Reassessment and sources

If the scale of distribution or the execution environment changes, compare the operating effort of installing, recovering and revoking kits.

Sources: [Q03](../research/Q03_github.md), [ADR-C03](./ADR-C03_verify-kit-provenance-at-consumption.md).
