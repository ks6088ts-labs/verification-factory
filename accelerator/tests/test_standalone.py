"""Tests for the third domain, the CLI, evidence freshness and the self-contained boundary. Synthetic data only."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import runpy
import shlex
from pathlib import Path

import pytest

from verigate import Oracle, load_pack
from verigate.cli import main
from verigate.examples import api_upgrade
from verigate.examples.demo import default_packs_dir, hand_cases, run_api_demo
from verigate.examples.evaluate import evaluate
from verigate.expr import FUNCTIONS
from verigate.probes import boundary_suite

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "packs"
DOCS = ROOT / "docs"
JP = {"name_order": "family_given"}


@pytest.fixture(scope="module")
def api_pack():
    return load_pack(PACKS / "api_v2")


def _run(case, build, settings=None):
    return api_upgrade.execute_case(case, build, settings)


# ---------------------------------------------------------------- third domain (Customer API v2)


def test_api_pack_needs_no_engine_change_and_derived_suite_finds_what_hand_cases_miss(api_pack):
    hand, derived = hand_cases(api_pack), boundary_suite(api_pack)
    for settings in ({}, JP):
        oracle = Oracle(api_pack, settings=settings)
        assert all(oracle.evaluate(c, _run(c, b, settings))["qualification"] == "Passed" for c in hand for b in ("v2-1.0", "v2-0.9"))
        assert all(oracle.evaluate(c, _run(c, "v2-1.0", settings))["qualification"] == "Passed" for c in derived)
        failed = {
            c["intent"]: {f["rule_id"] for lr in v["layers"].values() for f in lr["findings"]} for c in derived if (v := oracle.evaluate(c, _run(c, "v2-0.9", settings)))["qualification"] == "Failed"
        }
        assert set().union(*failed.values()) == {"API-LOSS-01", "API-MAP-BAL-01", "API-LOSS-02"}
        assert failed["boundary balance_minor: min"] == {"API-MAP-BAL-01"} and failed["boundary tags: items=10"] == {"API-LOSS-02"}


def test_participant_settings_are_part_of_the_expectation(api_pack):
    case = hand_cases(api_pack)[0]
    observed = _run(case, "v2-1.0", JP)
    assert Oracle(api_pack, settings=JP).evaluate(case, observed)["qualification"] == "Passed"
    wrong = Oracle(api_pack).evaluate(case, observed)
    assert wrong["qualification"] == "Failed"
    assert [f["rule_id"] for f in wrong["layers"]["LOSS"]["findings"]] == ["API-LOSS-01"]


def test_api_demo_reports_per_tenant_readiness():
    report = run_api_demo(PACKS)
    assert report["readiness"]["tenant-us"]["status"] == "Ready"
    assert report["readiness"]["tenant-jp"]["status"] == "NotReady"
    assert report["tenant_jp_correct_build_judged_with_default_settings"]["failed"] > 0


# ---------------------------------------------------------------- CLI


def _out(capsys):
    return json.loads(capsys.readouterr().out)


def test_demo_finds_bundled_packs_without_a_path(capsys, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # not the repository root: the old default "accelerator/packs" would fail here
    assert default_packs_dir() == PACKS
    assert main(["demo", "--domain", "api"]) == 0
    assert _out(capsys)["wave"] == "NotReady"
    monkeypatch.setattr("verigate.examples.demo.default_packs_dir", lambda: None)
    with pytest.raises(SystemExit) as exc:
        main(["demo"])
    assert exc.value.code == 2


def test_simulate_judge_with_settings_and_leaves(capsys, tmp_path):
    cases = tmp_path / "cases.jsonl"
    cases.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in hand_cases(load_pack(PACKS / "api_v2"))))
    obs = tmp_path / "obs.jsonl"
    assert main(["simulate", "api", "--build", "v2-1.0", "--settings", json.dumps(JP), "--cases", str(cases), "--out", str(obs)]) == 0
    capsys.readouterr()
    judge = ["judge", str(PACKS / "api_v2"), "--cases", str(cases), "--observations", str(obs)]
    assert main([*judge, "--settings", json.dumps(JP)]) == 0
    assert _out(capsys)["summary"] == {"Passed": 12}
    assert main(judge) == 1
    assert _out(capsys)["summary"]["Failed"] > 0
    assert main(["leaves", str(PACKS / "api_v2"), "--cases", str(cases), "--observations", str(obs), "--case-id", "A005", "--settings", json.dumps(JP)]) == 0
    assert _out(capsys)["unconstrained"] == []
    assert main(["leaves", str(PACKS / "api_v2"), "--cases", str(cases), "--observations", str(obs), "--case-id", "A010"]) == 2


def test_functions_lists_the_closed_registry(capsys):
    assert main(["functions"]) == 0
    assert set(_out(capsys)["functions"]) == set(FUNCTIONS)


@pytest.mark.parametrize("evidence_id", ["VG-DERIVED", "VG-PORTABILITY"])
def test_committed_evidence_is_current(evidence_id):
    # VG-MUTATION takes about a minute; `verigate evaluate --check evidence` covers it (make accelerator-standalone).
    for name, text in evaluate(PACKS, evidence_id).items():
        assert (ROOT / "evidence" / name).read_text(encoding="utf-8") == text, f"stale {name}: run `verigate evaluate --out evidence`"


def test_case_study_snapshot_matches_its_provenance():
    folder = ROOT / "evidence" / "case-study"
    provenance = json.loads((folder / "PROVENANCE.json").read_text())
    assert provenance["files"]
    for name, meta in provenance["files"].items():
        data = (folder / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == meta["sha256"], name
        assert json.loads(data)["evidence_id"] == meta["evidence_id"]
    assert {p.name for p in folder.iterdir()} == {*provenance["files"], "PROVENANCE.json"}


# ---------------------------------------------------------------- self-contained boundary (ADR-I12 in the source repository)


def _tracked(pattern: str) -> list[Path]:
    return sorted(p for p in ROOT.rglob(pattern) if not {".venv", "__pycache__", "build", ".pytest_cache"} & set(p.relative_to(ROOT).parts))


def test_source_never_imports_a_host_or_assumes_a_parent_checkout():
    for path in sorted((ROOT / "src").rglob("*.py")):
        tree = ast.parse(path.read_text())
        modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not any(m.split(".")[0] in {"factory", "tools"} for m in modules), path
        assert "accelerator/" not in path.read_text(), path


_LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)")


def test_markdown_links_stay_inside_this_directory():
    docs = _tracked("*.md")
    assert {"README.md", "README.ja.md"} <= {p.name for p in docs}
    for path in docs:
        text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
        for target in _LINK.findall(text):
            if re.match(r"^[a-z]+:", target) or target.startswith("#"):
                continue
            resolved = (path.parent / target.split("#")[0]).resolve()
            assert resolved.is_relative_to(ROOT), f"{path.relative_to(ROOT)} links outside: {target}"
            assert resolved.exists(), f"{path.relative_to(ROOT)} broken link: {target}"


def test_published_documents_are_not_programme_submissions():
    for path in _tracked("*.md"):
        text = path.read_text(encoding="utf-8").lower()
        for phrase in ("rubric", "section d", "thought-leadership", "thought leadership", "ソートリーダーシップ", "ルーブリック", "セクション d"):
            assert phrase not in text, (path.relative_to(ROOT), phrase)


# ---------------------------------------------------------------- the guides are executable


def _fenced(path: Path, language: str) -> list[str]:
    return re.findall(rf"```{language}\n(.*?)```", path.read_text(encoding="utf-8"), flags=re.DOTALL)


def test_configuration_guide_documents_every_function_and_check_type():
    from verigate.spec import CHECK_TYPES, FIELD_TYPES

    for guide in (DOCS / "configuration.md", DOCS / "configuration.ja.md"):
        text = guide.read_text(encoding="utf-8")
        for name in [*FUNCTIONS, *CHECK_TYPES, *FIELD_TYPES]:
            assert f"`{name}`" in text, (guide.name, name)


@pytest.mark.parametrize("guide", ["verification.md", "configuration.md"])
def test_guide_cli_commands_run(guide, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    commands = [line.strip() for block in _fenced(DOCS / guide, "bash") for line in block.splitlines() if line.strip().startswith("verigate ")]
    assert commands
    for command in commands:
        argv = shlex.split(command.replace('"$OUT"', str(tmp_path)).replace("$OUT", str(tmp_path)))[1:]
        expected = 1 if "# exit 1" in command else 0
        argv = argv[: argv.index("#")] if "#" in argv else argv
        assert main(argv) == expected, command
        capsys.readouterr()


# In the authoring guide, `<!-- file: PATH -->` before a block means "save this block as PATH" and
# `<!-- fragment: PATH -->` means "this block is part of PATH"; the tutorial must run as written from an empty directory.
_BLOCK = re.compile(r"(?:<!-- (file|fragment): (\S+) -->\n)?```(\w+)\n(.*?)```", flags=re.DOTALL)


@pytest.mark.parametrize("guide", ["authoring.md", "authoring.ja.md"])
def test_authoring_tutorial_runs_from_an_empty_directory(guide, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    fragments: list[tuple[str, dict]] = []
    commands = 0
    for marker, target, language, body in _BLOCK.findall((DOCS / guide).read_text(encoding="utf-8")):
        if marker == "file":
            (tmp_path / target).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / target).write_text(body, encoding="utf-8")
        elif marker == "fragment":
            fragments.append((target, json.loads(body)))
        elif language == "bash":
            for line in (raw.strip() for raw in body.splitlines()):
                if re.fullmatch(r"python \S+\.py", line):
                    runpy.run_path(str(tmp_path / line.split()[1]), run_name="__main__")
                elif line.startswith("verigate "):
                    assert main(shlex.split(line.split("#")[0])[1:]) == (1 if "# exit 1" in line else 0), line
                    capsys.readouterr()
                    commands += 1
    assert commands >= 8
    merged: dict = {}
    for target, fragment in fragments:
        assert target == "invoice_pack/pack.json" and not set(fragment) & set(merged)
        merged.update(fragment)
    assert merged == json.loads((tmp_path / "invoice_pack" / "pack.json").read_text(encoding="utf-8"))
    # The numbers the guide states in prose.
    assert len((tmp_path / "derived.jsonl").read_text(encoding="utf-8").splitlines()) == 35
    verdicts = [json.loads(v) for v in (tmp_path / "candidate-verdicts.jsonl").read_text(encoding="utf-8").splitlines()]
    failed = [v for v in verdicts if v["qualification"] == "Failed"]
    assert len(failed) == 2 and {f["rule_id"] for v in failed for lr in v["layers"].values() for f in lr["findings"]} == {"BIL-LOSS-02"}


@pytest.mark.slow
def test_verification_guide_python_runs(monkeypatch, tmp_path):
    monkeypatch.chdir(ROOT)
    namespace: dict = {"__name__": "verification_guide"}
    for block in _fenced(DOCS / "verification.md", "python"):
        exec(compile(block, "verification.md", "exec"), namespace)
    assert namespace["report"]["oracle_kill_rate"] > 0
