"""The declarative oracle reproduces every verdict of the earlier hand-written oracle on a frozen corpus (ADR-I11).

The fixture was produced by tools/oracle_parity.py from the hand-written engine before it was replaced. Any change to a
qualification, finding, note, rendering or ordering on 7,481 verdicts (both banks, every build, all twelve mutants,
reference-only and missing-XSD paths, baseline and extra probes, malformed observations) fails this test.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_declarative_oracle_matches_frozen_hand_written_verdicts():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import oracle_parity
    finally:
        sys.path.pop(0)
    frozen = json.loads((ROOT / "tests" / "fixtures" / "oracle_parity.json").read_text())
    current = oracle_parity.summarise(oracle_parity.corpus())
    changed = sorted(k for k, v in frozen["per_group"].items() if current["per_group"].get(k) != v)
    assert changed == []
    assert current["verdicts"] == frozen["verdicts"] == 7481
    assert current["sha256"] == frozen["sha256"]


def test_kit_rule_file_is_the_signed_domain_pack():
    kit_rules = (ROOT / "kit" / "rules" / "demo-profile-v1.json").read_bytes()
    pack = (ROOT / "accelerator" / "packs" / "payments_iso20022" / "pack.json").read_bytes()
    assert kit_rules == pack
