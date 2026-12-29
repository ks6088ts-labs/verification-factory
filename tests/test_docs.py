from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("check_docs", Path(__file__).resolve().parents[1] / "tools/check_docs.py")
assert SPEC is not None and SPEC.loader is not None
docs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(docs)


def write(root: Path, name: str, text: str = "# Heading\n") -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_pairs_are_required_in_both_directions(tmp_path):
    en = write(tmp_path, "one.md")
    ja = write(tmp_path, "two.ja.md")
    errors = docs.check(tmp_path, [en, ja])
    assert any("one.ja.md" in error for error in errors)
    assert any("two.md" in error for error in errors)


@pytest.mark.parametrize(
    "name",
    [
        "AGENTS.md",
        ".github/copilot-instructions.md",
        ".github/instructions/docs.instructions.md",
        ".github/skills/translate/SKILL.md",
        ".github/agents/review.agent.md",
        ".github/prompts/docs.prompt.md",
        ".github/pull_request_template.md",
        "synthetic/legacy-gateway/README.md",
    ],
)
def test_explicit_exceptions_do_not_need_pairs(tmp_path, name):
    path = write(tmp_path, name)
    assert not docs.check(tmp_path, [path])


def test_exceptions_are_not_blanket_directory_exemptions(tmp_path):
    path = write(tmp_path, ".github/skills/translate/guide.md")
    assert any("guide.ja.md" in error for error in docs.check(tmp_path, [path]))


@pytest.mark.parametrize("name", ["AGENTS.ja.md", ".github/instructions/docs.instructions.ja.md", "synthetic/legacy-gateway/README.ja.md", "guide.en.md"])
def test_noncanonical_names_are_rejected(tmp_path, name):
    path = write(tmp_path, name)
    assert docs.check(tmp_path, [path])


def test_adr_filenames_use_english_kebab_slugs(tmp_path):
    valid = [write(tmp_path, f"docs/adr/{name}") for name in ("README.md", "README.ja.md", "ADR-I10_shared-copilot-sdk-harness.md", "ADR-I10_shared-copilot-sdk-harness.ja.md")]
    assert not docs.check(tmp_path, valid)
    for stem in ("ADR-I11_設定駆動", "ADR-I11_Mixed_Case", "ADR-11_short-id"):
        pair = [write(tmp_path, f"docs/adr/{stem}.md"), write(tmp_path, f"docs/adr/{stem}.ja.md")]
        errors = docs.check(tmp_path, pair)
        assert len(errors) == 2 and all("english-kebab-slug" in error for error in errors)


def test_local_links_images_and_fragments(tmp_path):
    en = write(tmp_path, "README.md", "# Home\n[guide](docs/guide.md#same-1)\n![image](image.svg)\n[explicit](docs/guide.md#fixed)\n[query](docs/guide.md?plain=1#same)\n")
    ja = write(tmp_path, "README.ja.md")
    target = write(tmp_path, "docs/guide.md", '# Same\n## Same\n<a id="fixed"></a>\n')
    target_ja = write(tmp_path, "docs/guide.ja.md")
    write(tmp_path, "image.svg", "<svg/>")
    assert not docs.check(tmp_path, [en, ja, target, target_ja])


def test_reference_links_unicode_encoded_paths_and_setext_headings(tmp_path):
    en = write(tmp_path, "README.md", '# Home\n[日本語][guide]\n![image][pic]\n[guide][]\n[guide]\n\n[guide]: <docs/日本%20語.ja.md#%E8%A8%AD%E8%A8%88>\n[pic]: image.svg "title"\n')
    ja = write(tmp_path, "README.ja.md")
    target = write(tmp_path, "docs/日本 語.ja.md", "設計\n====\n")
    target_en = write(tmp_path, "docs/日本 語.md")
    write(tmp_path, "image.svg", "<svg/>")
    assert not docs.check(tmp_path, [en, ja, target, target_en])


def test_code_and_comments_are_not_links_but_heading_code_has_an_anchor(tmp_path):
    en = write(
        tmp_path,
        "README.md",
        "# `factory` API\n[self](#factory-api)\n`[inline](missing.md)`\n````md\n[fence](missing.md)\n```\n````\n~~~\n[tilde](missing.md)\n~~~\n<!-- [comment](missing.md) -->\n",
    )
    ja = write(tmp_path, "README.ja.md")
    assert not docs.check(tmp_path, [en, ja])


def test_balanced_and_escaped_destinations(tmp_path):
    en = write(tmp_path, "README.md", '# Home\n[one](docs/a(b).md)\n[two](docs/a\\(b\\).md "title")\n[space](<docs/a b.md>)\n')
    ja = write(tmp_path, "README.ja.md")
    paths = [en, ja]
    for stem in ("a(b)", "a b"):
        paths.extend([write(tmp_path, f"docs/{stem}.md"), write(tmp_path, f"docs/{stem}.ja.md")])
    assert not docs.check(tmp_path, paths)


def test_broken_targets_and_anchors_report_source_line(tmp_path):
    en = write(tmp_path, "README.md", "# Home\n[missing](missing.md)\n[fragment](README.ja.md#absent)\n")
    ja = write(tmp_path, "README.ja.md")
    errors = docs.check(tmp_path, [en, ja])
    assert any("README.md:2:" in error and "missing.md" in error for error in errors)
    assert any("README.md:3:" in error and "#absent" in error for error in errors)


def test_links_in_exempt_instructions_are_still_checked(tmp_path):
    path = write(tmp_path, "AGENTS.md", "# Guide\n[missing](missing.md)\n")
    assert any("missing.md" in error for error in docs.check(tmp_path, [path]))


def test_only_internal_documentation_links_into_internals(tmp_path):
    public = write(tmp_path, "README.md", "# Home\n[adr](docs/internals/notes/README.md)\n")
    agents = write(tmp_path, "AGENTS.md", "# Guide\n[internals](docs/internals/)\n")
    internal = write(tmp_path, "docs/internals/notes/README.md", "# ADRs\n[home](../../../README.md)\n[peer](./README.ja.md)\n")
    paths = [public, write(tmp_path, "README.ja.md"), agents, internal, write(tmp_path, "docs/internals/notes/README.ja.md")]
    errors = docs.check(tmp_path, paths)
    assert len(errors) == 2 and all("must not link into docs/internals/" in error for error in errors)
    assert any(error.startswith("README.md:2:") for error in errors) and any(error.startswith("AGENTS.md:2:") for error in errors)


def test_docs_directories_are_fixed(tmp_path):
    guides = [write(tmp_path, f"docs/{name}") for name in ("guide.md", "guide.ja.md", "research/note.md", "research/note.ja.md")]
    assert not docs.check(tmp_path, guides)
    stray = [write(tmp_path, f"docs/guides/{name}") for name in ("guide.md", "guide.ja.md")]
    errors = docs.check(tmp_path, stray)
    assert len(errors) == 2 and all("only these directories" in error for error in errors)


def test_external_links_are_not_fetched(tmp_path):
    en = write(tmp_path, "README.md", "# Home\n[web](https://example.invalid/x#missing)\n[mail](mailto:nobody@example.invalid)\n[web2](//example.invalid/path)\n")
    ja = write(tmp_path, "README.ja.md")
    assert not docs.check(tmp_path, [en, ja])


def test_heading_slugs_remove_markup_preserve_unicode_and_disambiguate():
    assert docs.heading_ids("# Hello, **world**!\n## Hello, **world**!\n## 設計：`API` と ID\n") == {"hello-world", "hello-world-1", "設計api-と-id"}
    assert docs.heading_slugs("# Same\n## Same\n") == ["same", "same-1"]


def test_discovery_uses_git_and_includes_new_but_not_ignored_files(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    write(tmp_path, ".gitignore", ".private/\n")
    en = write(tmp_path, "README.md")
    ja = write(tmp_path, "README.ja.md")
    write(tmp_path, ".private/notes.md")
    assert set(docs.discover(tmp_path)) == {en, ja}


def test_main_returns_failure_for_invalid_documentation(tmp_path, capsys):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    write(tmp_path, "README.md")
    assert docs.main(tmp_path) == 1
    assert "README.ja.md" in capsys.readouterr().err
