# ADR-I02 Orchestrate with an explicit SQL-persisted state graph and role agents

English | [日本語](./ADR-I02_sql-persisted-state-graph-and-role-agents.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted; SQL graph retained, runtime selection superseded by I10 |
| First issued/revised | 2026-11-02 / 2026-11-24 |
| Related | PRD 14.1.5, 14.1.6, 14.3; US-09, US-19; NFR-08, NFR-12 |

This record is for engineers who change how a verification run progresses. Fixed code moves a run from stage to stage and saves its state in SQL. AI agents explore only inside a stage. They do not choose the order of stages or the result.

## Context and options

One run has to combine five agent roles, waits for people, and recovery after a failure. It must also never commit the same result twice.

| Option | Decision |
| --- | --- |
| One general agent for all stages | Rejected: the LLM would decide pass/fail, approval and monitoring |
| Agent Framework multi-agent conversation | Rejected: stage order and human decision points are fixed rules |
| Durable Task / Durable Extension | Alternative: good for long waits, but would add a second state authority beside SQL |
| **SQL state graph plus autonomous agents within roles (selected)** | Stages, commits and resumption are deterministic; agents explore inside a stage |

## Decision

**State and recovery.** A run has two separate values. Execution status says how far it has progressed: Queued, Running, WaitingForHuman, Completed, Failed, Expired or Cancelled. Qualification says what the tests showed: Unknown, Passed, Failed or Incomplete.

Each stage writes its artifacts to deterministic paths. It then commits the stage row, the run row and the Outbox events **in one transaction**. A resumed run skips the stages that are already committed. Leases that expire prevent two workers from executing the same run.

**Limits on every agent.** Typed tools, run-wide budgets and allowlists apply to every agent. [ADR-I10](./ADR-I10_shared-copilot-sdk-harness.md) later replaced Agent Framework as the runtime that enforces them.

SQL keeps four things when a run resumes: budget reservations, usage, the frozen company settings and usage per role.

One response can still exceed the token budget. When that happens, the tools requested by that response and all later calls are stopped.

**Adaptive testing.** A2, the conversion-testing agent, works in a loop: it reads the mandatory results, forms hypotheses, runs probes and plans again. Requests to change the oracle are always rejected and escalated to a person.

**Comparison without AI.** A baseline without AI runs with the same budgets and tools.

## Consequences and validation

**Recovery.** The old [EV-RECOVERY](../evidence/azure/EV-RECOVERY.json) stopped runs at 12 points over six stages and left out the final stage. Revalidation extended this to 14 points over all seven stages. It reproduced a defect: a run could remain Running after the final commit. The fix takes the terminal status only from the committed qualification. Local tests then showed that runs resume, with one evidence artifact and zero duplicate Outbox events. On 2026-12-12 the 14 stops were repeated in an Azure job, and all 14 runs resumed with the same result ([record](../evidence/azure/EV-RECOVERY.20261212.json)).

**Agent limits.** Unit tests show three things:

- A2 chooses different probes when the evidence differs.
- A refused request to change the oracle is recorded.
- The reason for stopping is kept when a budget runs out.

**Usage totals.** The old [EV-CLOUD-E2E](../evidence/EV-CLOUD-E2E.json) left A5, the evidence-drafting agent, out of total usage. It therefore proves neither a run-wide budget nor a cost ceiling. The corrected version records A5 and the usage from before a resumption.

## Reassessment conditions

- **Approval waits of several days make leases or polling a burden.** Compare Durable Extension, while keeping a single authority for approvals.
- **Measurements show value in one role delegating to another,** for example A2 asking A1 to investigate. Add handoffs as permitted transitions in the graph.
