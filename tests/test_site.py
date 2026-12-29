from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_site", ROOT / "tools/build_site.py")
assert SPEC is not None and SPEC.loader is not None
site = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(site)

XSD = ROOT / "kit/schemas/iso20022/pacs.008.001.08.xsd"
FILES = {"docs/guide.md", "docs/guide.ja.md", "src/app.py"}


def page(body: str) -> str:
    return f'<html><body><main id="top">{body}</main></body></html>'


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
        ("<button>x</button>", "not allowed"),
    ],
)
def test_broken_pages_are_rejected(root, body, message):
    assert message in errors(root, body)


def test_language_differences_are_rejected(root):
    assert "languages differ" in errors(root, "<p>a</p><ul><li>b</li></ul>", "<p>a</p>")
    assert "links differ" in errors(root, '<p><a href="#top">a</a></p>', "<p>a</p>")


@pytest.mark.parametrize("lang", site.PAGES)
def test_the_contents_list_every_chapter_in_order(lang):
    text = (ROOT / f"site/page.{lang}.html").read_text(encoding="utf-8")
    contents = re.search(r"<nav.*?</nav>", text, re.DOTALL)
    assert contents is not None
    listed = re.findall(r'href="#([^"]+)">([^<]+)', contents[0])
    assert listed == re.findall(r'<h2 id="([^"]+)">([^<]+)', text)
    assert len(listed) == 11


def test_dark_is_the_default_whatever_the_system_prefers():
    style = (ROOT / "site/style.css").read_text(encoding="utf-8")
    assert re.search(r"^:root \{\s*color-scheme: dark;", style, re.MULTILINE)
    assert ":root:has(#theme-light:checked)" in style
    assert "prefers-color-scheme" not in style
    for lang in site.PAGES:
        switch = re.search(r'<input[^>]*id="theme-light"[^>]*>', (ROOT / f"site/page.{lang}.html").read_text(encoding="utf-8"))
        # Without autocomplete="off", some browsers restore a checked box after a reload.
        assert switch is not None and "checked" not in switch[0] and 'autocomplete="off"' in switch[0]


def test_stale_data_fails_the_check(monkeypatch, tmp_path, capsys):
    (tmp_path / "site").mkdir()
    (tmp_path / "site/data.json").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(site, "ROOT", tmp_path)
    monkeypatch.setattr(site, "compute", lambda: {"kpi": {}})
    assert site.main(["--check"]) == 1
    assert "stale" in capsys.readouterr().err


def test_the_note_on_the_page_is_the_one_that_the_faulty_gateway_cuts():
    note = json.loads((ROOT / "site/data.json").read_text(encoding="utf-8"))["note"]
    assert (note["full_length"], note["kept_length"], note["lost_length"]) == (174, 140, 34)
    assert note["lost"] == "DEPOSIT4933 REFUND3683 DEPOSIT7185"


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
        for length in (1, 140, 141, 174, 215):
            schema.assertValid(etree.fromstring(Gateway(build).convert(LegacyTransfer.model_validate({**case, "remittance": ["x" * length]})).encode()))
