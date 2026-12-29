from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_site", ROOT / "tools/build_site.py")
assert SPEC is not None and SPEC.loader is not None
site = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(site)

XSD = ROOT / "kit/schemas/iso20022/pacs.008.001.08.xsd"
FILES = {"docs/guide.md", "docs/guide.ja.md", "src/app.py"}


def page(body: str, strings: str = '{"ok": "OK"}') -> str:
    return f'<html><body><main id="top">{body}</main><script type="application/json" id="strings">{strings}</script></body></html>'


@pytest.fixture
def root(tmp_path):
    for name, text in {"docs/guide.md": "# Guide\n## First step\n", "docs/guide.ja.md": "# ガイド\n## 最初の手順\n", "src/app.py": ""}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


def errors(root: Path, en: str, ja: str | None = None) -> str:
    return "\n".join(site.check(root, {"en": page(en), "ja": page(en if ja is None else ja)}, FILES))


def test_repository_links_follow_the_language(root):
    en = '<p><a href="repo:docs/guide.md#first-step">guide</a> <a href="repo:src">code</a></p>'
    ja = '<p><a href="repo:src">コード</a> <a href="repo:docs/guide.md#最初の手順">ガイド</a></p>'
    assert not errors(root, en, ja)
    assert site.resolve("repo:docs/guide.md", "ja", root, FILES)[0].endswith("/blob/main/docs/guide.ja.md")
    assert site.resolve("repo:src", "ja", root, FILES)[0].endswith("/tree/main/src")


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('<a href="repo:docs/missing.md">x</a>', "does not exist"),
        ('<a href="repo:docs/guide.md#nowhere">x</a>', "no heading"),
        ('<a href="repo:docs/internals/README.md">x</a>', "private"),
        ('<a href="#nowhere">x</a>', "no element with id"),
        ('<a href="docs/guide.md">x</a>', "unexpected link"),
        ('<img src="https://example.com/x.png">', "from another site"),
        ('<p id="a"></p><p id="a"></p>', "duplicate id"),
        ("<div><p></div>", "does not close"),
    ],
)
def test_broken_pages_are_rejected(root, body, message):
    assert message in errors(root, body)


def test_language_differences_are_rejected(root):
    assert "languages differ" in errors(root, "<p>a</p><ul><li>b</li></ul>", "<p>a</p>")
    assert "links differ" in errors(root, '<p><a href="#top">a</a></p>', "<p>a</p>")
    pages = {"en": page("", '{"ok": "OK", "ng": "No"}'), "ja": page("")}
    assert "one language only" in "\n".join(site.check(root, pages, FILES))


def test_stale_data_fails_the_check(monkeypatch, tmp_path, capsys):
    (tmp_path / "site").mkdir()
    (tmp_path / "site/data.json").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(site, "ROOT", tmp_path)
    monkeypatch.setattr(site, "compute", lambda: {"kpi": {}})
    assert site.main(["--check"]) == 1
    assert "stale" in capsys.readouterr().err


def test_simulators_reproduce_the_recorded_incident_and_drill():
    data = json.loads((ROOT / "site/data.json").read_text(encoding="utf-8"))
    first, fixed = data["rounds"][:2]
    # Everything passed except that the run stopped early: the first design accepted it, the current one does not.
    assert (data["readiness"]["first:puppy"][0], first["approved"]) == (first["readiness"], True) == ("Ready", True)
    assert (data["readiness"]["fixed:puppy"][0], fixed["approved"]) == (fixed["readiness"], False) == ("Unknown", False)
    assert [r["verdict"] for r in data["rounds"]].count("fail") == 3
    surge = data["drills"]["banks"]["bank-b"]["runs"]["surge_during_fallback@1.5"]
    record = json.loads((ROOT / "docs/evidence/azure/EV-DRILL.20261227.json").read_text(encoding="utf-8"))
    recorded = [d for d in record["drills"] if d["bank"] == "bank-b" and d["scenario"] == "surge_during_fallback"]
    assert [(d["passed"], d["resume_s"], d["backlog_clear_after_input_end_s"], d["peak_backlog"]) for d in recorded] == [(surge["passed"], surge["resume"], surge["clear"], surge["peak"])]


@pytest.mark.skipif(not XSD.is_file(), reason="the official schema is not redistributed; `make schemas` downloads it, and `make test` runs that first")
def test_truncated_notes_pass_the_official_format_check():
    from lxml import etree

    from factory.iso.legacy import LegacyTransfer
    from factory.sut.gateway import Gateway

    schema = etree.XMLSchema(etree.parse(str(XSD)))
    case = json.loads((ROOT / "kit/cases/templates.jsonl").read_text(encoding="utf-8").splitlines()[0])["input"]
    for party, bic in (("debtor", "BKBBJPJTXXX"), ("creditor", "BKAAJPJTXXX")):
        case[party]["bic"] = bic
    for build in ("gw-b-1.3", "gw-b-1.4"):
        for length in (1, 140, 141, 215):
            schema.assertValid(etree.fromstring(Gateway(build).convert(LegacyTransfer.model_validate({**case, "remittance": ["x" * length]})).encode()))
