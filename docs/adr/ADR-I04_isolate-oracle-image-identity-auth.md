# ADR-I04 Isolate the oracle with a separate image, identity and authentication

English | [日本語](./ADR-I04_isolate-oracle-image-identity-auth.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted (implemented; unauthorized access denied on Azure) |
| First issued/revised | 2026-11-02 |
| Related | PRD US-05, US-06, 14.4 |

This record is for engineers and reviewers who need to know why a test result can be trusted. The oracle is the independent judge that decides pass or fail. It runs apart from the software under test and the AI agents, with its own image, identity and access rules.

## Context

An agent that generates tests or claims and can also read the answers will drift toward passes that it manufactured itself. A prompt that says “do not read the answers” is not a control. The separation has to be enforced outside the prompt.

## Decision

Separate the oracle at five layers:

| Layer | Isolation |
| --- | --- |
| Code | `factory.oracle` never imports `factory.sut`, the system under test (enforced by a test). An independent reference model decides |
| Data | The answer catalogue (`golden/`) is **only in the oracle image**. CI checks both images |
| Execution identity | Each bank has a dedicated managed identity for its oracle |
| Network/authentication | Ingress is internal. Easy Auth admits **only that bank's data-plane and evaluation identities** (`allowedPrincipals` + `allowedApplications`) |
| Change control | CODEOWNERS covers the rules, answers and oracle. CI regenerates the answers and requires no difference |

The oracle gives a verdict for each layer of checks:

| Layer | What it checks |
| --- | --- |
| L1 | XSD (message schema) |
| L2 | Usage rules |
| L3 | Semantic invariants |
| L4 | Omission |
| L5 | Replay and state |
| EXP | Expected results |

If the oracle cannot decide, for example because an XSD is missing or the oracle raises an exception, the result is `Incomplete` or `Error`. It is **never a pass**.

## Consequences and validation

**Detection.** The oracle rejected no correct build. It detected 24/24 critical mutations (12 types × 2 banks), and three runs agreed ([EV-ORACLE](../evidence/azure/EV-ORACLE.json)).

**Why the omission layer matters.** One Bank-B defect truncates remittance information at 140 characters while the message still conforms to the XSD. It passes L1. Only L4 catches the 20 affected cases.

**Access.** On Azure, Bank-B's oracle returned 403 when Bank-A's identity called it ([EV-ACCESS-CLOUD](../evidence/azure/EV-ACCESS-CLOUD.json)).

**An error by the author.** The oracle also exposed a wrong expectation. The bank identifier (BIC) `12AAJPJT` is valid under ISO 9362, so the expected value was corrected.

## Reassessment conditions

- **Usage guides or XSDs for a real payment rail become available.** Replace DemoProfile, the synthetic rule set, and rebuild the catalogue with expert review.
- **The catalogue becomes too large for the image.** Move it to storage used only by the oracle, with RBAC for the oracle identity alone.
