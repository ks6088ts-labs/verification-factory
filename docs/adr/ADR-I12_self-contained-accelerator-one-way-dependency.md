# ADR-I12 Keep the accelerator self-contained with a one-way dependency

English | [日本語](./ADR-I12_self-contained-accelerator-one-way-dependency.ja.md)

| Item | Value |
| --- | --- |
| Status | Design adopted; local implementation enforced in CI, not published |
| First issued/revised | 2026-11-25 / 2026-12-11 (unsubmitted blog draft moved out of `accelerator/`) |
| Related | ADR-I11, C01 |

This record is for engineers who change `accelerator/`, the verigate toolkit, or who plan to publish it. The factory depends on verigate, and verigate depends on nothing in the factory. CI proves this by copying the directory elsewhere and running it alone. It has not been published as a separate repository.

## Context and options

[ADR-I11](./ADR-I11_declarative-oracle-and-domain-packs.md) put the engine in `accelerator/`. The code was there, but the directory could not be used on its own:

- Its README relied on `make` targets and links of the host project.
- The white paper and the blog draft were in `docs/submission/`.
- `verigate demo` used `accelerator/packs` as its default path. A copied directory passed the tests, but the demo raised `FileNotFoundError` (measured 2026-11-25).
- All evidence came from `tools/accelerator_eval.py`, which needs `factory`.

The toolkit could therefore not be published or reused alone. A repackaged factory would not count as a separate contribution.

| Option | Decision |
| --- | --- |
| Describe the boundary in documents only | Rejected: the dependency stays invisible and drifts back |
| Move it to its own repository now and depend on a pinned Git revision | Not now: publication is the author's decision and needs approval. Creating a second repository first would complicate the locked workspace and CI |
| **A self-contained directory in this repository, enforced by tests and by a CI run of the copied directory, extractable with `git subtree split`** | Selected |

## Decision

This record owns the one-way boundary in the [shared invariants](./README.md#shared-invariants).

**What the directory contains.** `accelerator/` holds its code, three packs, documents (README, white paper, configuration and verification guides), tests and evidence. It never imports `factory` or `tools` and never names a parent path.

**How tests enforce it.** `accelerator/tests/test_standalone.py` rejects imports of the host, `accelerator/` paths in source code, links that leave the directory, and wording about the host project or the review process. It also executes every command and Python block in the two guides.

**Evidence has two sources.**

- `verigate evaluate` regenerates VG-DERIVED, VG-MUTATION and VG-PORTABILITY deterministically. With `--check`, it fails if they are stale.
- Other records need the host: EV-PARITY, EV-DERIVED, EV-MUTATION, EV-PORTABILITY, EV-ORACLE, EV-MODEL and EV-ACCESS-CLOUD. `accelerator/evidence/case-study/` holds byte-identical copies with a `PROVENANCE.json`. `tools/accelerator_eval.py --sync-case-study` refreshes them, and `tests/test_accelerator_boundary.py` checks them.

**The standalone check.** `make accelerator-standalone` is part of `make ci-test` and CI. It copies only `accelerator/` to an empty directory and installs the versions pinned in `uv.lock` (`uv export --package verigate`). It then runs the tests, both demos and `verigate evaluate --check evidence`.

**A third domain to test generality.** `api_v2` (Customer API v1 → v2) was written after the engine. It has new layer names and observation keys and a setting per participant. It has no replay layer and no golden file.

**What stays outside.** Mappings specific to the host and unpublished drafts, such as the blog draft, stay outside the directory. `accelerator/docs/` is not part of the top-level `docs/` layout.

## Consequences and validation

These results were measured on 2026-11-25, locally and with synthetic data.

**The copy works alone.** Outside this repository, it passes 36 tests, both demos and the evidence check in about 2 min 20 s.

**The engine carried over to `api_v2`.** The loader, language, engine, adapters and derivation needed no change. The new pack exposed one hard-coded observation key in `leaf_sensitivity`, which is now a parameter.

**The derived cases added value there too.**

- The hand-authored cases miss all three seeded defects. 7 of 52 derived cases catch them.
- The kill rate rises from 0.500 to 0.878.
- A correct build that is judged with the wrong tenant settings fails 8 of 12 cases.

**Burdens.**

- A change to the core, a pack or an example requires regenerating the VG evidence.
- The case-study copies must be synced, and about 280 KB is duplicated.
- CI takes about 2 min longer.

**Unproven.** Publication as a separate repository and packs written by third parties. When this record was last revised, running the verigate-based oracle on Azure was also unproven. The payments oracle has since run there, on 2026-12-12 (ADR-I11).

## Reassessment and sources

- **The publication route is decided.** If verigate moves to its own repository, the factory should depend on a published, pinned version. Remove the workspace member and the sync.
- **Syncing the case-study copies costs more than it protects.** Reassess the copies.

Sources:

- [Accelerator README, section 11](../../accelerator/README.md#11-relationship-to-the-case-study), [accelerator evidence](../../accelerator/evidence/README.md), [verification guide](../../accelerator/docs/verification.md)
- [accelerator_standalone.sh](../../scripts/accelerator_standalone.sh), [test_standalone.py](../../accelerator/tests/test_standalone.py), [test_accelerator_boundary.py](../../tests/test_accelerator_boundary.py)
- Git documentation, `git subtree` (contrib). <https://github.com/git/git/blob/master/contrib/subtree/git-subtree.adoc>
