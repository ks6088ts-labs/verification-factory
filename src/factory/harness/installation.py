"""Explicit, checksum-verified runtime preparation; never download during an agent run."""

from __future__ import annotations

import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from factory.config import get_settings
from factory.harness.config import RUNTIME_VERSION, SDK_VERSION, HarnessConfigError


def runtime_directory() -> Path:
    return Path(sys.prefix) / "share" / "factory" / "copilot-runtime" / RUNTIME_VERSION


def runtime_binary() -> Path:
    configured = get_settings().factory_copilot_cli
    if configured is not None:
        candidates = [configured.resolve()]
    else:
        filename = "copilot-runtime.exe" if sys.platform == "win32" else "copilot-runtime"
        candidates = list(runtime_directory().glob(f"prebuilds/*/{filename}"))
    if len(candidates) != 1 or not candidates[0].is_file() or not os.access(candidates[0], os.X_OK):
        raise HarnessConfigError("pinned Copilot runtime is unavailable; run make harness-runtime")
    return candidates[0]


def prepare_runtime() -> Path:
    if version("microsoft-copilot-sdk") != SDK_VERSION:
        raise HarnessConfigError("Copilot SDK version does not match the harness")
    env = {k: v for k, v in os.environ.items() if k not in {"COPILOT_CLI_DOWNLOAD_BASE_URL", "COPILOT_SKIP_CLI_DOWNLOAD"}}
    env["COPILOT_CLI_EXTRACT_DIR"] = str(runtime_directory())
    subprocess.run(  # noqa: S603 - fixed module and version, using this interpreter; no model-supplied command.
        [sys.executable, "-m", "copilot", "download-runtime", "--version", RUNTIME_VERSION], env=env, check=True, timeout=600
    )
    return runtime_binary()
