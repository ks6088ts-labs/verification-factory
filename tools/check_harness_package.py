"""Install the built wheel outside the checkout, reusing the environment's locked dependencies."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZipFile

from factory.config import reset_settings_cache
from factory.harness.config import load_bundle


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    wheel = root / "build" / "dist" / f"migration_resilience_factory-{project['version']}-py3-none-any.whl"
    accelerator = tomllib.loads((root / "accelerator" / "pyproject.toml").read_text())["project"]
    toolkit = root / "build" / "dist" / f"verigate-{accelerator['version']}-py3-none-any.whl"
    if not wheel.is_file() or not toolkit.is_file():
        raise RuntimeError("build the wheel before checking the packaged harness")
    with ZipFile(toolkit) as archive:
        if archive.read(f"verigate-{accelerator['version']}.dist-info/licenses/LICENSE") != (root / "accelerator" / "LICENSE").read_bytes():
            raise RuntimeError("verigate wheel licence differs from the standalone distribution")
    dependencies = next(Path(path) for path in sys.path if Path(path).name == "site-packages")
    for key in ("FACTORY_HARNESS_DIR", "FACTORY_RUNTIME_POLICY"):
        os.environ.pop(key, None)
    reset_settings_cache()
    expected = load_bundle("bank-a", root=root / ".github").sha256
    with tempfile.TemporaryDirectory(prefix="factory-wheel-") as temporary:
        directory = Path(temporary)
        venv = directory / "venv"
        subprocess.run(["uv", "venv", "--python", sys.executable, str(venv)], check=True)
        python = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        subprocess.run(["uv", "pip", "install", "--python", str(python), "--no-deps", str(wheel), str(toolkit)], check=True)
        env = {**os.environ, "PYTHONPATH": str(dependencies)}
        code = """
import sys
from pathlib import Path
import factory, verigate
from factory.harness.config import load_bundle, configuration_root
prefix = Path(sys.prefix).resolve()
assert Path(factory.__file__).resolve().is_relative_to(prefix), factory.__file__
assert Path(verigate.__file__).resolve().is_relative_to(prefix), verigate.__file__
import factory.oracle.engine
bundle = load_bundle('bank-a')
assert bundle.sha256 == sys.argv[1], 'source/wheel harness mismatch'
assert (configuration_root() / 'mcp.json').is_file()
assert len(bundle.agents) == 5
print('Installed wheel: matching harness digest; no checkout or CWD dependency')
"""
        subprocess.run([str(python), "-c", code, expected], cwd=directory, env=env, check=True)


if __name__ == "__main__":
    main()
