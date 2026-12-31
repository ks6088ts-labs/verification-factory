# ADR-I06 Use one deterministic monitoring engine and batch evaluation to meet latency targets

English | [日本語](./ADR-I06_single-deterministic-monitor-batch-evaluation.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted (implementation changed after measurement) |
| First issued/revised | 2026-11-02 |
| Related | PRD US-15, US-16, NFR-05, NFR-06; [ADR-E05](./ADR-E05_deterministic-cutover-monitoring.md) |

This record is for engineers who change or scale cutover monitoring. One engine with fixed rules raises every alert, and an AI agent only explains it. The first version missed no anomaly, but its p95 detection latency was almost 27 seconds. Evaluating data in batches brought this down to about half a second.

## Context and options

During a cutover, two events must be recorded within 5 s, without waiting for an LLM: a threshold breach and a **loss of observations (Unknown)**.

| Option | Decision |
| --- | --- |
| Duplicate with Fabric Real-Time Intelligence/Activator | Conditional extension (ADR-E05), after the misses and latency of a single engine have been measured |
| Azure Monitor log alerts as verdicts | Rejected: they work on a scale of minutes and cannot hold decisions about freshness, lost data or approval suspension as state. They are used for notifications |
| **One persistent deterministic engine (one Container Apps replica) + SQL (selected)** | Rules, durations, freshness and deduplication are kept as state in the database that is the authority for decisions |

## Measurement-driven change

The load was equivalent to B0, the reference load in the PRD: 20 participants and about 92 windows per second for 60 s, with 1% duplicates. The anomalies were labeled in advance.

| Version | Precision/recall | Detection latency p95 | Detection after freshness expiry |
| --- | --- | --- | --- |
| Database round trips per window (initial) | 1.0/1.0 | **26,727 ms** (missed the 5,000 ms target) | About 26,700 ms |
| Batched, freshness first (old measured version) | 1.0/1.0 | **531 ms** local / **484 ms, 506 ms** (SQLite in an Azure Container Apps Job, two runs) | 284 ms / 31–58 ms |

The first version made about 10 database round trips per window. Windows arrived faster than they were processed, so the freshness checks waited in a queue.

No anomaly was missed in either version. **The quality metrics alone did not reveal the latency failure.**

## Decision

**One replica, one fixed order.** Every second, one replica checks freshness, evaluates the windows as a batch and then processes the notification Outbox. For each rule and subject, an open alert absorbs new facts, which prevents duplicate alerts.

**The LLM only explains.** Agent A4 writes explanations on its own thread. The alert is saved first, even if the LLM fails; a test forces this failure.

**No simple rollback after the irreversible point.** That point is the simulated finality of settlement. After it, the system does not recommend a simple rollback. The product never executes any of the options.

**Fixes made after revalidation**

- An alert is now saved before its windows are marked as processed. Before the fix, an interruption lost the alert.
- Windows are retried, and the wave stays Suspended while an alert is open. The whole sequence is not a single transaction.
- A partial gap in the data is no longer read as zero.
- After the irreversible point, options offered earlier are refused. The server checks the state and pending decisions again.

The version with these fixes was rerun in an Azure job on 2026-12-12. Precision and recall were 1.0 and p95 was 469 ms, using SQLite inside the job ([record](../evidence/azure/EV-MONITOR.20261212.json)). The path through the alliance's Azure SQL is still unmeasured.

## Reassessment conditions

- **Before claiming production equivalence, measure again.** Latency was measured on SQLite inside the job. The path through the alliance's Azure SQL (S1) adds round trips.
- **There are more banks than one replica can handle.** Shard by participant, because the rule state is kept per participant.
- **A single point of failure becomes unacceptable.** Compare the duplication in ADR-E05 using measurements. Inputs missing for both engines would remain a problem.
