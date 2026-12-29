from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


public = load("check_public")
redaction = load("public_redact")
# Built from parts so that this file itself never carries a term or identifier.
TERM = "zebra" + "corn"
HOST = "laptop-of-someone" + ".local"
HANDLE = "@someone" + "_microsoft"
FQDN = "ca-x-portal." + "brightfield-" + "0a1b" + "2c3d" + ".japaneast.azurecontainerapps.io"
ENVIRONMENT = "cap6-" + "991231"
REGISTRY = "crc" + "ap6991231a1b2c3.azurecr.io"


def tree(root: Path, files: dict[str, str], terms: str | None = None) -> Path:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    if terms is not None:
        files = {**files, public.TERMS_FILE.as_posix(): terms}
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


def test_private_terms_fail_outside_internals_including_paths(tmp_path):
    root = tree(tmp_path, {"README.md": f"# Home\nBuilt for the {TERM.title()} event\n", f"docs/{TERM}.md": "# x\n", "docs/internals/notes.md": f"{TERM}\n"}, terms=f"# comment\n{TERM}\n")
    found = {(f.path, f.line) for f in public.check(root)}
    assert found == {("README.md", 2), (f"docs/{TERM}.md", 0)}


def test_allowed_identifier_covers_an_embedded_term(tmp_path):
    term, repo = "cap" + "stone", "am" + "a-cap" + "stone"
    root = tree(tmp_path, {"deploy.sh": f'key="{repo}.${{ENV_NAME}}.tfstate"\nenv={term}-cap6\necho "the {term} project"\n'}, terms=term)
    assert [(f.line, f.text) for f in public.check(root)] == [(3, term)]


def test_identity_patterns_need_no_term_list_and_snapshot_drops_evidence_allowance(tmp_path):
    root = tree(tmp_path, {"README.md": f"Owner {HANDLE}\n", "docs/evidence/local/EV-X.json": f'{{"host": "{HOST}"}}\n'})
    assert [f.path for f in public.check(root)] == ["README.md"]
    assert [f.path for f in public.check(root, snapshot=True)] == ["README.md", "docs/evidence/local/EV-X.json"]


def test_redaction_keeps_case_study_copies_identical_and_rehashes_provenance(tmp_path):
    record = json.dumps({"evidence_id": "EV-A", "host": HOST, "azure_client_id": "11111111-2222-3333-4444-555555555555", "detail": f"403 for url 'https://{FQDN}/evaluate'"}, indent=1) + "\n"
    provenance = {"source_repository": "x", "files": {"EV-A.json": {"source_path": "docs/evidence/azure/EV-A.json", "sha256": "stale"}}}
    root = tree(tmp_path, {"docs/evidence/azure/EV-A.json": record, "accelerator/evidence/case-study/EV-A.json": record, "accelerator/evidence/case-study/PROVENANCE.json": json.dumps(provenance)})
    assert redaction.redact(root) == ["accelerator/evidence/case-study/EV-A.json", "docs/evidence/azure/EV-A.json"]
    source, copy = (root / "docs/evidence/azure/EV-A.json").read_bytes(), (root / "accelerator/evidence/case-study/EV-A.json").read_bytes()
    assert source == copy and json.loads(source)["azure_client_id"] == "00000000-0000-0000-0000-000000000000"
    assert json.loads((root / redaction.PROVENANCE).read_text())["files"]["EV-A.json"]["sha256"] == hashlib.sha256(copy).hexdigest()
    assert public.check(root, snapshot=True) == []
    (root / "docs/internals").mkdir()
    with pytest.raises(SystemExit):
        redaction.main([str(root)])


def test_deployed_resource_names_are_rejected_in_a_snapshot_and_redacted_from_evidence(tmp_path):
    record = json.dumps(
        {
            "requirements": ["US-09", "A6", "A7"],
            "agents": ["A1"],
            "azd_env": ENVIRONMENT,
            "resource_group": f"rg-{ENVIRONMENT}",
            "host": f"caj-eval-a1b2c3-{ENVIRONMENT}-q27g7nc",
            "app_image": f"{REGISTRY}/factory/app-{ENVIRONMENT}:1",
            "adapter": "case" + "6_oracle_adapter",
        }
    )
    root = tree(tmp_path, {"guide.md": f"Measured on {ENVIRONMENT}\n", "docs/evidence/azure/EV-B.json": record, "docs/evidence/README.md": f"`{ENVIRONMENT}`\n"})
    assert {f.path for f in public.check(root)} == {"guide.md"}
    assert {f.path for f in public.check(root, snapshot=True)} == {"guide.md", "docs/evidence/azure/EV-B.json", "docs/evidence/README.md"}
    redaction.redact(root)
    assert json.loads((root / "docs/evidence/azure/EV-B.json").read_text()) == {
        "requirements": ["US-09"],
        "agents": ["A1"],
        "azd_env": "redacted-env",
        "resource_group": "rg-redacted-env",
        "host": "caj-eval-redacted-env-q27g7nc",
        "app_image": "redacted-registry.azurecr.io/factory/app-redacted-env:1",
        "adapter": "case" + "6_oracle_adapter",
    }


@pytest.fixture
def snapshot_source(tmp_path, monkeypatch):
    source = tree(tmp_path / "source", {"public.txt": "synthetic public content\n", "docs/internals/private.txt": "synthetic private content\n"})
    (source / "scripts").mkdir()
    script = source / "scripts/public_snapshot.sh"
    shutil.copyfile(TOOLS.parent / "scripts/public_snapshot.sh", script)
    script.chmod(0o700)
    shutil.copyfile(TOOLS.parent / "Makefile", source / "Makefile")
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # Exercise the shell/Git export without recursively running its validation suite.
    uv = bin_dir / "uv"
    uv.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$SNAPSHOT_UV_CALLS"\n')
    uv.chmod(0o700)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("TMPDIR", str(temporary))
    monkeypatch.setenv("SNAPSHOT_UV_CALLS", str(tmp_path / "uv-calls.txt"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for variable in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES", "PUBLIC_OUT"):
        monkeypatch.delenv(variable, raising=False)
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Synthetic Publisher")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "publisher@example.invalid")
    subprocess.run(["git", "add", "-A"], cwd=source, check=True)
    subprocess.run(
        ["git", "commit", "-qm", "Synthetic fixture\n\nCo-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"],
        cwd=source,
        check=True,
    )
    return source, temporary


@pytest.mark.parametrize("explicit_output", [False, True])
def test_make_public_snapshot_supports_default_and_explicit_output(snapshot_source, explicit_output):
    source, temporary = snapshot_source
    requested = temporary / "explicit output"
    command = ["make", "public-snapshot"]
    if explicit_output:
        command.append(f"PUBLIC_OUT={requested}")
    result = subprocess.run(command, cwd=source, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    outputs = list(temporary.iterdir())
    assert len(outputs) == 1
    output = outputs[0]
    if explicit_output:
        assert output == requested
    assert str(output) in result.stdout
    assert (output / "public.txt").read_text() == "synthetic public content\n"
    assert not (output / "docs/internals").exists()
    assert subprocess.check_output(["git", "rev-list", "--count", "HEAD"], cwd=output, text=True).strip() == "1"
    assert (source / "docs/internals/private.txt").is_file()
    assert subprocess.check_output(["git", "status", "--porcelain"], cwd=source, text=True) == ""


def test_default_snapshot_rejects_dirty_source_before_creating_output(snapshot_source):
    source, temporary = snapshot_source
    (source / "public.txt").write_text("uncommitted change\n")
    result = subprocess.run(["make", "public-snapshot"], cwd=source, capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert "uncommitted changes" in result.stderr
    assert not list(temporary.iterdir())
