# ADR-D03 Add document retention when required; do not centralize bank details

English | [日本語](./ADR-D03_document-retention-when-required.ja.md)

| Item | Value |
| --- | --- |
| Status | Conditional extension |
| First issued/revised | 2026-10-27/2026-11-02 |

## Context and options

Evidence has to be kept somewhere, and some of it contains bank details. Three options were compared:

- collect all evidence in a central SharePoint;
- keep the originals inside each bank and manage only the documents that may be shared;
- use the MVP approach, which is Blob storage inside each bank with signatures and review.

## Decision

In the MVP, the original records stay inside each bank. Details, free text and hashes derived from transactions are never sent to the centre.

Purview and similar products are candidates if there is a requirement for retention, submission or eDiscovery.

## Consequences and validation

Record how the original artifacts, signatures, references to content, acceptance by a person and publishable documents relate to each other. Test retention, deletion, legal hold and key recovery.

A regulatory-record label or write-once (WORM) storage does not guarantee that the content is valid or that the evidence will be accepted the first time.

## Reassessment and sources

Reconsider when audit and retention requirements, or the terms of existing contracts, become clear. Check where Foundry stores data and what Purview covers separately for each integrated feature.

Sources: [Q04](../research/Q04_m365_copilot_studio_purview.md), [PRD](../prd.md).
