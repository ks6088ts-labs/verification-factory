"""The accelerator is self-contained (ADR-I12): its case-study evidence is a frozen, byte-identical copy of promoted records."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import accelerator_eval  # noqa: E402


def test_case_study_snapshot_equals_promoted_records():
    folder = accelerator_eval.CASE_STUDY_DIR
    for name, source in accelerator_eval.CASE_STUDY_SOURCES.items():
        assert (folder / name).read_bytes() == (ROOT / source).read_bytes(), f"{name}: run `uv run python tools/accelerator_eval.py --sync-case-study`"
    assert json.loads((folder / "PROVENANCE.json").read_text()) == accelerator_eval.case_study_provenance()


def test_factory_depends_on_the_accelerator_one_way():
    for path in (ROOT / "accelerator").rglob("*.py"):
        if ".venv" not in path.parts:
            assert "from factory" not in path.read_text() and "import factory" not in path.read_text(), path
