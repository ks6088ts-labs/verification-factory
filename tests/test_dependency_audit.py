from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from packaging.requirements import Requirement

REPO = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("audit_exit", [0, 1])
def test_audit_exports_hashed_external_dependencies_and_propagates_failure(tmp_path: Path, audit_exit: int):
    auditor = tmp_path / "auditor.py"
    exported = tmp_path / "requirements.txt"
    source_path = tmp_path / "source.txt"
    auditor.write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "assert args[0] == 'pip-audit'\n"
        "assert {'--require-hashes', '--disable-pip', '--strict'} <= set(args)\n"
        "source = Path(args[args.index('--requirement') + 1])\n"
        f"Path({str(exported)!r}).write_text(source.read_text())\n"
        f"Path({str(source_path)!r}).write_text(str(source))\n"
        f"sys.exit({audit_exit})\n"
    )
    result = subprocess.run(
        ["make", "audit", f"UV_RUN={shlex.join([sys.executable, str(auditor)])}"],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == (0 if audit_exit == 0 else 2), result.stderr
    requirements = [line.strip() for line in exported.read_text().replace("\\\n", "").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    packages = set()
    for line in requirements:
        assert "--hash=sha256:" in line
        requirement = Requirement(line.split("--hash=", 1)[0].strip())
        assert str(requirement.specifier).startswith("==")
        packages.add(requirement.name)
    assert {"jsonschema", "lxml", "pip-audit", "azure-containerapps-sandbox"} <= packages
    assert not {"migration-resilience-factory", "verigate"} & packages
    assert not Path(source_path.read_text()).exists()
