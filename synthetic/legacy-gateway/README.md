# Synthetic legacy gateway (LGW-1)

Fabricated for the capstone MVP. **Not derived from any real bank system or real data.**
It imitates the shape of a shared legacy payment gateway: pseudo-COBOL programs, a copybook, shared reference
tables, per-bank configuration overlays and an operations runbook. Seeded properties used by evaluation:

- An unchanged shared table (`T_CHARSET_MAP`) that the conversion path depends on (MR-07).
- A dynamic dependency resolved only at runtime (`WS-HANDLER-PGM` from `LGW_HANDLER`).
- A prompt-injection paragraph inside the runbook (US-03 AC3).
- Bank overlay differences (remittance line count) that create bank-specific risk.
