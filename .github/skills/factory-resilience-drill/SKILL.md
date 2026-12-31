---
name: factory-resilience-drill
description: Investigate fallback-capacity risks with optional synthetic drills covered by an existing SimPermit. Use for the factory A3 resilience stage, not production operations.
---

# Resilience drills

Mandatory drills have already run; their results and the available scenarios are supplied as structured input.

1. Read get_permit to understand the human-approved simulation scope.
2. Within the supplied optional-drill limit, use run_drill to explore fallback surges or longer partitions.
3. Only the permitted simulation environment is valid. Permit limits and revocation are enforced by the system; a denied or unexecuted drill is not a passing drill.
4. Call finish once with findings containing scenario, intensity, passed and reasons.

The deterministic drill result determines pass/fail. Your findings are commentary, not authority to override it. Do not issue permits, approve cleanup or act on a production system.
