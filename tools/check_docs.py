"""Check tracked/new Markdown pairs and local references without network access."""

from __future__ import annotations

import html
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
# GitHub reads exactly one pull request template file, so it is a single bilingual file rather than a pair.
TOOL_NAMES = {"AGENTS.md", "SKILL.md", "copilot-instructions.md", "pull_request_template.md"}
TOOL_SUFFIXES = (".instructions.md", ".agent.md", ".prompt.md")
FIXTURES = Path("synthetic/legacy-gateway")
INTERNALS = Path("docs/internals")
ADR_DIR = Path("docs/adr")
DOCS = Path("docs")
# Public guides sit directly in docs/; a new directory needs a role in docs/README.md first.
DOCS_DIRS = {"adr", "evidence", "images", "internals", "research"}
ADR_NAME = re.compile(r"(?:README|ADR-[0-9A-Z]{3}_[a-z0-9]+(?:-[a-z0-9]+)*)(?:\.ja)?\.md")


class Link(NamedTuple):
    target: str
    line: int


def is_tool_file(path: Path) -> bool:
    return path.name in TOOL_NAMES or path.name.endswith(TOOL_SUFFIXES)


def is_exception(path: Path) -> bool:
    return is_tool_file(path) or path.is_relative_to(FIXTURES)


def discover(root: Path) -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "*.md"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    return sorted({root / name.decode("utf-8") for name in result.stdout.split(b"\0") if name})


def mask_code(text: str, *, inline: bool = True) -> str:
    text = re.sub(r"<!--.*?-->", lambda match: re.sub(r"[^\n]", " ", match[0]), text, flags=re.DOTALL)
    lines = text.splitlines(keepends=True)
    fence = ""
    for index, line in enumerate(lines):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            lines[index] = re.sub(r"[^\n]", " ", line)
            if re.fullmatch(rf" {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}[ \t]*\n?", line):
                fence = ""
        elif marker:
            fence = marker[1]
            lines[index] = re.sub(r"[^\n]", " ", line)
        elif line.startswith(("    ", "\t")):
            lines[index] = re.sub(r"[^\n]", " ", line)
    text = "".join(lines)
    if inline:
        text = re.sub(r"(`+)(?!`)(.*?)(?<!`)\1(?!`)", lambda match: re.sub(r"[^\n]", " ", match[0]), text, flags=re.DOTALL)
    return text


def slug(heading: str) -> str:
    heading = re.sub(r"<[^>]*>", "", heading)
    heading = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", heading)
    heading = html.unescape(heading).lower()
    heading = "".join(char for char in heading if char in "_- " or char.isspace() or unicodedata.category(char)[0] in "LNM")
    return re.sub(r"\s", "-", heading)


def heading_slugs(text: str) -> list[str]:
    clean = mask_code(text, inline=False)
    headings: list[str] = []
    lines = clean.splitlines()
    for index, line in enumerate(lines):
        atx = re.match(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        if atx:
            headings.append(atx[1])
        elif index and re.fullmatch(r" {0,3}(?:=+|-+)\s*", line) and lines[index - 1].strip() and not lines[index - 1].lstrip().startswith("|"):
            headings.append(lines[index - 1].strip())
    anchors: set[str] = set()
    ordered: list[str] = []
    for heading in headings:
        base = slug(heading)
        candidate = base
        suffix = 0
        while candidate in anchors:
            suffix += 1
            candidate = f"{base}-{suffix}"
        anchors.add(candidate)
        ordered.append(candidate)
    return ordered


def heading_ids(text: str) -> set[str]:
    clean = mask_code(text, inline=False)
    anchors = set(heading_slugs(text))
    anchors.update(html.unescape(match[2]) for match in re.finditer(r"<[a-z][^>]*\b(?:id|name)\s*=\s*(['\"])(.*?)\1", clean, flags=re.IGNORECASE))
    return anchors


def closing(text: str, start: int, opening: str, end: str) -> int | None:
    depth = 1
    index = start + 1
    while index < len(text):
        if text[index] == "\\":
            index += 2
            continue
        if text[index] == opening:
            depth += 1
        elif text[index] == end:
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return None


def destination(text: str) -> str:
    text = text.strip()
    if text.startswith("<"):
        end = text.find(">")
        return text[1:end] if end >= 0 else text
    match = re.match(r"(?:\\.|[^\s])+", text)
    return re.sub(r"\\([\\()[\] ])", r"\1", match[0]) if match else ""


def label(text: str) -> str:
    return " ".join(text.split()).casefold()


def links(text: str) -> list[Link]:
    clean = mask_code(text)
    definitions = {label(match[1]): destination(match[2]) for match in re.finditer(r"^ {0,3}\[([^\]\n]+)\]:[ \t]*(.+)$", clean, flags=re.MULTILINE)}
    clean = re.sub(r"^ {0,3}\[[^\]\n]+\]:[^\n]*", lambda match: " " * len(match[0]), clean, flags=re.MULTILINE)
    found: list[Link] = []
    for match in re.finditer(r"(?<!\\)\[", clean):
        start = match.start()
        end = closing(clean, start, "[", "]")
        if end is None:
            continue
        after = end + 1
        target = ""
        if after < len(clean) and clean[after] == "(":
            close = closing(clean, after, "(", ")")
            if close is not None:
                target = destination(clean[after + 1 : close])
        elif after < len(clean) and clean[after] == "[":
            close = closing(clean, after, "[", "]")
            if close is not None:
                target = definitions.get(label(clean[after + 1 : close] or clean[start + 1 : end]), "")
        else:
            target = definitions.get(label(clean[start + 1 : end]), "")
        if target:
            found.append(Link(html.unescape(target), clean.count("\n", 0, start) + 1))
    return found


def check(root: Path, paths: list[Path]) -> list[str]:
    errors: list[str] = []
    anchors: dict[Path, set[str]] = {}
    for path in sorted(paths):
        relative = path.relative_to(root)
        if not path.is_file():
            errors.append(f"{relative}: tracked Markdown file is missing")
            continue
        name = path.name
        if relative.parent == ADR_DIR and not ADR_NAME.fullmatch(name):
            errors.append(f"{relative}: ADR files are named ADR-<ID>_<english-kebab-slug>(.ja).md")
        if relative.is_relative_to(DOCS) and len(relative.parts) > 2 and relative.parts[1] not in DOCS_DIRS:
            errors.append(f"{relative}: docs/ holds guides and only these directories: {', '.join(sorted(DOCS_DIRS))}")
        if name.endswith(".ja.md"):
            english = path.with_name(name[:-6] + ".md")
            if is_tool_file(english) or relative.is_relative_to(FIXTURES):
                errors.append(f"{relative}: tool files and evaluation inputs must not have translated siblings")
        if not is_exception(relative):
            counterpart = path.with_name(name[:-6] + ".md" if name.endswith(".ja.md") else name[:-3] + ".ja.md")
            if name.endswith(".en.md"):
                errors.append(f"{relative}: English canonical files use .md, not .en.md")
            if not counterpart.is_file():
                errors.append(f"{relative}: missing translation counterpart {counterpart.relative_to(root)}")
        text = path.read_text(encoding="utf-8")
        for link in links(text):
            url = urlsplit(link.target)
            if url.scheme or url.netloc:
                continue
            target_path = unquote(url.path)
            target = (root / target_path.lstrip("/") if target_path.startswith("/") else path.parent / target_path).resolve() if target_path else path.resolve()
            prefix = f"{relative}:{link.line}:"
            if not target.is_relative_to(root.resolve()):
                errors.append(f"{prefix} local link leaves repository: {link.target}")
            elif not target.exists():
                errors.append(f"{prefix} missing local target: {link.target}")
            elif not relative.is_relative_to(INTERNALS) and target.is_relative_to((root / INTERNALS).resolve()):
                errors.append(f"{prefix} public documentation must not link into {INTERNALS}/: {link.target}")
            elif url.fragment and target.suffix == ".md":
                if target not in anchors:
                    anchors[target] = heading_ids(target.read_text(encoding="utf-8"))
                fragment = unquote(url.fragment)
                if fragment not in anchors[target] and fragment.removeprefix("user-content-") not in anchors[target]:
                    errors.append(f"{prefix} missing heading anchor: {link.target}")
    return errors


def main(root: Path = ROOT) -> int:
    errors = check(root, discover(root))
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Documentation pairs and local references are consistent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
