"""Independent oracle for the payment-rail reference scenario. Judges observations (SUT outputs) layer by layer; never consults an LLM.

The rules are data: ``kit/rules/demo-profile-v1.json`` is the signed DemoProfile v1 domain pack, and the judgement is made
by the domain-neutral ``verigate`` engine (ADR-I11). Layers: L1 XSD, L2 DemoProfile usage rules, L3 semantic invariants,
L4 information loss, L5 replay/state, EXP golden (or reference) expectation. A layer that cannot run is Incomplete/Error,
which can never count as a pass (US-06 AC3). The verdicts are identical to the earlier hand-written oracle on a frozen
corpus (tests/test_oracle_parity.py).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from factory.kit.schemas import load_schema
from verigate import Oracle as PackOracle
from verigate import load_pack

PACK_FILE = Path("rules") / "demo-profile-v1.json"


class Oracle:
    def __init__(self, kit_dir: Path, golden_dir: Path | None, bank_id: str, currency: str = "JPY") -> None:
        self.kit_dir = kit_dir
        self.bank_id = bank_id
        self.currency = currency
        self.pack = load_pack(kit_dir / PACK_FILE)
        self.profile = self.pack.data
        self.rule_version = self.pack.version
        self.golden: dict[str, Any] = {}
        if golden_dir is not None:
            path = golden_dir / bank_id / "expectations.json"
            if path.exists():
                self.golden = json.loads(path.read_text())
        self._engine = PackOracle(self.pack, self.golden, {"currency": currency}, self._schema)

    def _schema(self, schema: dict[str, Any]) -> tuple[Any | None, str | None]:
        # The XSD is pinned in the kit's SchemaSet (fetched at build time, never redistributed), not inside the pack.
        return load_schema(self.kit_dir, schema["ref"])

    def evaluate(self, case: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]:
        return self._engine.evaluate(case, observation)
