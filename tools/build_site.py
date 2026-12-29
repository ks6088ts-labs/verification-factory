"""Build the public white paper (GitHub Pages): one self-contained HTML file per language.

`site/page.en.html` and `site/page.ja.html` hold the text, `site/style.css` the shared look and `site/images/` the
pictures. The page has no script, tabs or buttons: the contents are plain links, and one checkbox switches the dark
default to light with CSS alone. Measured numbers are never typed by hand where
`site/data.json` has them: `--data` computes that file from the code of this repository and from the evidence JSON.

Usage:
    uv run python tools/build_site.py --data    # regenerate site/data.json
    uv run python tools/build_site.py           # check everything, then write build/site/
    uv run python tools/build_site.py --check   # check only

Page syntax:
    href="repo:docs/prd.md#anchor"   a file of this repository; the target and the anchor must exist. The Japanese page
                                     links to the `.ja.md` sibling when there is one
    {{kpi.mandatory}}                a value from site/data.json
    {{asset:docs/images/x.png}}      a data URI
    {{revision}}                     the commit that the page was built from
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from html.parser import HTMLParser
from itertools import zip_longest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_docs  # noqa: E402

REPOSITORY = "https://github.com/ks6088ts-labs/verification-factory"
PAGES = {"en": "index.html", "ja": "ja/index.html"}
AZURE = "docs/evidence/azure"
LOCAL = "docs/evidence/local"
COVER = "site/images/cover.jpg"  # the picture that other sites show next to a link
MIME = {".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".webp": "image/webp"}


def read_json(root: Path, name: str) -> Any:
    return json.loads((root / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------- data


def note(root: Path) -> dict[str, Any]:
    """The payment note of one mandatory case, before and after the faulty build of Bank-B's gateway."""
    from lxml import etree

    from factory.iso.legacy import LegacyTransfer
    from factory.sut.gateway import Gateway

    with (root / "kit/cases/templates.jsonl").open(encoding="utf-8") as lines:
        transfer = next(c["input"] for c in map(json.loads, lines) if c["template_id"] == "B001")
    transfer["debtor"]["bic"], transfer["creditor"]["bic"] = "BKBBJPJTXXX", "BKAAJPJTXXX"
    document = etree.fromstring(Gateway("gw-b-1.3").convert(LegacyTransfer.model_validate(transfer)).encode())
    kept = "".join(e.text or "" for name in ("Ustrd", "AddtlRmtInf") for e in document.iter("{*}" + name))
    full = " ".join(transfer["remittance"])
    if not full.startswith(kept):
        raise ValueError("the faulty build no longer cuts the end of the note; the page describes that fault")
    return {"kept": kept, "lost": full[len(kept) :], "full_length": len(full), "kept_length": len(kept), "lost_length": len(full) - len(kept)}


def kpis(root: Path) -> dict[str, Any]:
    oracle = read_json(root, f"{AZURE}/EV-ORACLE.20261227.json")["actual"]
    bank_b = oracle["bank-b"]
    banks = [oracle["bank-a"], bank_b]
    holdout = read_json(root, f"{AZURE}/EV-HOLDOUT.20261227.json")["summary"]["detection_rate"]
    cost = read_json(root, f"{AZURE}/EV-COST.20261227.json")["days"]["2026-12-26"]
    monitor = read_json(root, f"{AZURE}/EV-MONITOR-CLOUD.20261227.json")
    access = [r for r in read_json(root, f"{AZURE}/EV-ACCESS-CLOUD.20261227.json")["results"] if r["probe"].startswith(("other bank", "federation"))]
    approval = read_json(root, f"{AZURE}/EV-APPROVAL.20261227.json")["cases"]
    parity = read_json(root, f"{LOCAL}/EV-PARITY.json")["actual"]
    failed = bank_b["seeded_defect_build"]["failed"]
    return {
        "mandatory": bank_b["mandatory_cases"],
        "bank_b_failed": failed,
        "bank_b_passed": bank_b["mandatory_cases"] - failed,
        "ai": f"{holdout['ai'] * 100:.0f}",
        "random": f"{holdout['random'] * 100:.0f}",
        "defects": sum(b["mutants_total"] for b in banks),
        "defects_found": sum(b["mutants_killed"] for b in banks),
        "false_rejects": sum(b["false_rejects_on_correct_build"] for b in banks),
        "forbidden": len(access),
        "forbidden_refused": sum(r["actual"] == "denied" for r in access),
        "approval": len(approval),
        "approval_ok": sum(c["ok"] for c in approval),
        "cost": f"{cost['total']:.2f}",
        "cost_containers": f"{cost['services']['Azure Container Apps']:.2f}",
        "cost_logs": f"{cost['services']['Log Analytics']:.2f}",
        "monitor_p95_s": f"{monitor['detection_latency_ms']['p95'] / 1000:.1f}",
        "monitor_problems": len(monitor["truth"]),
        "parity": f"{parity['verdicts']:,}",
        "judge_lines": parity["before"]["oracle_python_lines"],
    }


def compute(root: Path = ROOT) -> dict[str, Any]:
    return {"note": note(root), "kpi": kpis(root)}


def dump(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"


# ---------------------------------------------------------------------- pages

# Word order differs between the languages, so inline elements are not compared in order; link targets are counted.
INLINE = {"a", "b", "br", "code", "em", "strong"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Page(HTMLParser):
    """Collects what both languages must share: elements, ids, data attributes and link targets."""

    def __init__(self, text: str) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: list[str] = []
        self.links: list[str] = []
        self.loads: list[str] = []
        self.skeleton: list[str] = []
        self.targets: Counter[str] = Counter()
        self.open: list[str] = []
        self.errors: list[str] = []
        self.feed(text)
        self.close()
        if self.open:
            self.errors.append(f"unclosed elements: {self.open}")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag not in VOID:
            self.open.append(tag)
        if "id" in values:
            self.ids.append(values["id"])
        if "href" in values and tag == "a":
            self.links.append(values["href"])
        self.loads += [value for name, value in values.items() if (name == "src" or (tag == "link" and name == "href")) and re.match(r"(?:https?:)?//", value)]
        if tag in ("script", "button"):
            self.errors.append(f"line {self.getpos()[0]}: <{tag}> is not allowed; the page only has to be read")
        if tag == "a" and "data-language" not in values:
            target = values.get("href", "")
            # Japanese headings have their own anchors, so only the file is compared.
            self.targets[target.partition("#")[0] if target.startswith("repo:") else target] += 1
        if tag in INLINE and "id" not in values:
            return
        shared = [f"{k}={v}" for k, v in sorted(values.items()) if k in ("id", "class", "for", "name", "value", "type") or (k.startswith("data-") and k != "data-label")]
        self.skeleton.append(" ".join([tag, *shared]))

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID:
            return
        if not self.open or self.open[-1] != tag:
            self.errors.append(f"line {self.getpos()[0]}: </{tag}> does not close {self.open[-1:] or 'anything'}")
        else:
            self.open.pop()


def localized(path: str, lang: str, files: set[str]) -> str:
    japanese = re.sub(r"(\.drawio\.svg|\.md)$", r".ja\1", path)
    return japanese if lang == "ja" and japanese in files else path


def resolve(target: str, lang: str, root: Path, files: set[str]) -> tuple[str, str | None]:
    """Returns the public URL of a `repo:` target and an error when the target or its anchor does not exist."""
    path, _, anchor = target.removeprefix("repo:").partition("#")
    path = localized(path, lang, files)
    folder = path.rstrip("/")
    is_folder = not path or any(name.startswith(folder + "/") for name in files)
    if path.startswith(check_docs.INTERNALS.as_posix()):
        return "", f"{target}: private documents must not be linked"
    if path not in files and not is_folder:
        return "", f"{target}: {path} does not exist in the repository"
    if anchor and anchor not in check_docs.heading_ids((root / path).read_text(encoding="utf-8")):
        return "", f"{target}: no heading #{anchor} in {path}"
    url = f"{REPOSITORY}/{'tree' if is_folder else 'blob'}/main/{folder}" if path else REPOSITORY
    return url + (f"#{anchor}" if anchor else ""), None


def lookup(data: dict[str, Any], path: str) -> str:
    value: Any = data
    for key in path.split("."):
        value = value[int(key)] if isinstance(value, list) else value[key]
    return str(value)


def expand(text: str, data: dict[str, Any], root: Path, revision: str) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match[1]
        if name == "revision":
            return html.escape(revision)
        if name.startswith("asset:"):
            path = root / name.removeprefix("asset:")
            return f"data:{MIME[path.suffix]};base64,{base64.b64encode(path.read_bytes()).decode()}"
        return html.escape(lookup(data, name))

    return re.sub(r"\{\{([\w:./-]+)\}\}", replace, text)


def assemble(body: str, lang: str, root: Path, files: set[str]) -> str:
    style = (root / "site/style.css").read_text(encoding="utf-8")
    policy = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    body = re.sub(r'href="(repo:[^"]*)"', lambda m: f'href="{resolve(m[1], lang, root, files)[0]}"', body)
    return body.replace("</head>", f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n<style>\n{style}</style>\n</head>', 1)


def check(root: Path, pages: dict[str, str], files: set[str]) -> list[str]:
    errors: list[str] = []
    parsed = {lang: Page(text) for lang, text in pages.items()}
    for lang, page in parsed.items():
        where = f"site/page.{lang}.html"
        errors += [f"{where}: {e}" for e in page.errors]
        errors += [f"{where}: duplicate id {i}" for i in sorted({i for i in page.ids if page.ids.count(i) > 1})]
        errors += [f"{where}: loads {url} from another site" for url in page.loads]
        for link in page.links:
            if link.startswith("repo:"):
                _, error = resolve(link, lang, root, files)
                errors += [f"{where}: {error}"] if error else []
            elif link.startswith("#") and link[1:] not in page.ids:
                errors.append(f"{where}: no element with id {link[1:]}")
            elif not link.startswith(("#", "https://", "./", "../")):
                errors.append(f"{where}: unexpected link {link!r}")
        if "docs/internals" in pages[lang]:
            errors.append(f"{where}: mentions the private directory")
    en, ja = parsed["en"], parsed["ja"]
    for index, (a, b) in enumerate(zip_longest(en.skeleton, ja.skeleton)):
        if a != b:
            errors.append(f"the languages differ at element {index}: {a!r} (en), {b!r} (ja), after {en.skeleton[max(0, index - 3) : index]}")
            break
    if en.targets != ja.targets:
        errors.append(f"links differ: only en {dict(en.targets - ja.targets)}, only ja {dict(ja.targets - en.targets)}")
    return errors


def repository_files(root: Path) -> set[str]:
    listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root, check=True, capture_output=True).stdout
    return {name for name in listed.decode("utf-8").split("\0") if name and (root / name).is_file()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--data", action="store_true", help="regenerate site/data.json and stop")
    mode.add_argument("--check", action="store_true", help="check the sources without writing the pages")
    parser.add_argument("--out", type=Path, default=ROOT / "build/site")
    parser.add_argument("--revision", default="local", help="shown in the footer, for example the commit")
    args = parser.parse_args(argv)
    path = ROOT / "site/data.json"
    current = dump(compute())
    if args.data:
        path.write_text(current, encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
        return 0
    if not path.is_file() or path.read_text(encoding="utf-8") != current:
        print("site/data.json is stale; run `uv run python tools/build_site.py --data`", file=sys.stderr)
        return 1
    data, files = json.loads(current), repository_files(ROOT)
    pages = {lang: expand((ROOT / f"site/page.{lang}.html").read_text(encoding="utf-8"), data, ROOT, args.revision) for lang in PAGES}
    if errors := check(ROOT, pages, files):
        print("\n".join(errors), file=sys.stderr)
        return 1
    if args.check:
        print("site: both languages, links and data are consistent")
        return 0
    for lang, name in PAGES.items():
        target = args.out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(assemble(pages[lang], lang, ROOT, files), encoding="utf-8")
        print(f"wrote {target} ({target.stat().st_size // 1024} KB)")
    shutil.copyfile(ROOT / COVER, args.out / "cover.jpg")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
