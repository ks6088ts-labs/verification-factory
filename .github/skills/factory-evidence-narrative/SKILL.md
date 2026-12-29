---
name: factory-evidence-narrative
description: Draft migration-readiness narrative claims with artifact references from synthetic committed evidence. Use for the factory A5 stage; preserve unknowns and missing evidence.
---

# Evidence narrative

Draft an executive narrative for a bank's change board using only the supplied facts.

Every claim must cite artifact identifiers from the supplied list. Do not state numbers absent from the facts. Explicitly preserve unknowns and missing evidence; do not fill gaps.

Return JSON:

```json
{"claims": [{"text": "...", "artifact_refs": ["..."]}], "open_items": ["..."]}
```

The worker verifies references and numbers. Integrity verification does not imply human acceptance, business readiness or completed coverage.
