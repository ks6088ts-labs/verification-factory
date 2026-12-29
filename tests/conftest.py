from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from factory.config import PROJECT_ROOT, get_settings, reset_settings_cache
from factory.eval.harness import _reset_template_databases, _signed_local_kit, isolated_data_dir


@pytest.fixture()
def env() -> Iterator[Path]:
    """Isolated local stores plus a freshly signed copy of the kit."""
    with isolated_data_dir() as tmp:
        if template := get_settings().database_url_template:
            _reset_template_databases(template)
        _signed_local_kit(tmp)
        yield tmp


@pytest.fixture()
def harness_root(tmp_path, monkeypatch):
    root = tmp_path / "harness-config"
    for directory in ("agents", "skills", "harness"):
        shutil.copytree(PROJECT_ROOT / ".github" / directory, root / directory)
    monkeypatch.setenv("FACTORY_HARNESS_DIR", str(root))
    reset_settings_cache()
    yield root
    reset_settings_cache()
