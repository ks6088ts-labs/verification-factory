"""Fail when files that will be published carry private terms or organisation-specific identifiers.

The public release is this tree without `docs/internals/` (see `make public-snapshot`). Two pattern sets apply to every
tracked or new file outside that directory, including file paths:

- private terms, one regular expression per line in `docs/internals/public-terms.txt`. The list stays private, so it is
  absent from a snapshot and only the built-in patterns run there;
- built-in identity patterns (personal host names, enterprise-managed user handles, internal tenant names, the
  hostnames of a real Container Apps environment and the names of deployed Azure resources), which never depend on the
  private list.

`ALLOWED` names the few deliberate exceptions. Entries marked private-only cover raw evidence and its index, which the
snapshot redacts (`tools/public_redact.py`), so `--snapshot` rejects them.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
INTERNALS = "docs/internals/"
TERMS_FILE = Path("docs/internals/public-terms.txt")
EVIDENCE_INDEX = ("docs/evidence/README.md", "docs/evidence/README.ja.md")
EVIDENCE = ("docs/evidence/*.json", "docs/evidence/*/*.json", "accelerator/evidence/case-study/*.json")
BUILT_IN = (
    r"(?<![\w-])[A-Za-z0-9][\w-]*\.local\b",
    r"@[A-Za-z0-9-]+_microsoft\b",
    r"@microsoft\.com\b",
    r"\bMngEnv\w*|\bMCAPS\w*",
    r"\b[a-z]+-[0-9a-f]{8}\.[a-z0-9]+\.azurecontainerapps\.io\b",
    r"\bcrcap6\w*|\b[0-9a-f]{6}-cap6\b|\bcap6-\d{6}\b",
)


class Allowed(NamedTuple):
    paths: tuple[str, ...]
    text: str
    private_only: bool = False


ALLOWED = (
    # Deployment-compatible identifiers kept on purpose: state key, GitHub environments and CodeQL categories.
    Allowed(("*",), r"ama-capstone\.[^\s\"'|]*?(?:\$\(azd env get-value AZURE_ENV_NAME\))?\.tfstate"),
    Allowed(("*",), r"capstone-(?:&(?:amp;)*lt;env&(?:amp;)*gt;|<env>|\$\{\{ inputs\.environment \}\}|\$\{var\.environment_name\}|cap6|python|actions|iac)(?![\w-])"),
    # Raw evidence is never edited: its historical wording and its JSON keys stay as recorded.
    Allowed(EVIDENCE, r"Case 6|case6_oracle_adapter"),
    Allowed(("tools/accelerator_eval.py", "tools/evidence_index.py"), r"case6_oracle_adapter"),
    Allowed(EVIDENCE, BUILT_IN[0], private_only=True),
    Allowed(EVIDENCE, BUILT_IN[4], private_only=True),
    Allowed((*EVIDENCE, *EVIDENCE_INDEX), BUILT_IN[5], private_only=True),
    # Documented sample environment names, not a running deployment.
    Allowed(("infra/DEPLOY.md", "infra/DEPLOY.ja.md", "tests/test_deploy.py"), r"cap6-2611(?:08|09|10)"),
    # Byte-preserved evaluation input and the accelerator's own wording guard.
    Allowed(("synthetic/legacy-gateway/README.md",), r"capstone"),
    Allowed(("accelerator/tests/test_standalone.py", "tools/check_public.py"), r".+"),
)


class Finding(NamedTuple):
    path: str
    line: int
    text: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.text!r} must not appear outside {INTERNALS}"


def discover(root: Path) -> list[str]:
    result = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root, check=True, capture_output=True)
    names = {name.decode("utf-8") for name in result.stdout.split(b"\0") if name}
    return sorted(name for name in names if not name.startswith(INTERNALS) and (root / name).is_file())


def load_terms(root: Path) -> list[re.Pattern[str]]:
    path = root / TERMS_FILE
    if not path.is_file():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [re.compile(line, re.IGNORECASE) for line in lines if line and not line.startswith("#")]


def allowed_spans(path: str, line: str, snapshot: bool) -> list[tuple[int, int]]:
    # An allowed identifier (such as a state key) may contain a private term, so allowances cover spans of the line.
    entries = [e for e in ALLOWED if not (snapshot and e.private_only) and any(fnmatch.fnmatch(path, glob) for glob in e.paths)]
    return [match.span() for entry in entries for match in re.finditer(entry.text, line, re.IGNORECASE)]


def scan(path: str, text: str, patterns: list[re.Pattern[str]], snapshot: bool) -> list[Finding]:
    findings: list[Finding] = []
    for number, line in enumerate([path, *text.splitlines()]):
        matches = [match for pattern in patterns for match in pattern.finditer(line)]
        spans = allowed_spans(path, line, snapshot) if matches else []
        findings.extend(Finding(path, number, m[0]) for m in matches if not any(s <= m.start() and m.end() <= e for s, e in spans))
    return findings


def check(root: Path, snapshot: bool = False) -> list[Finding]:
    patterns = [*load_terms(root), *(re.compile(p) for p in BUILT_IN)]
    combined = re.compile("|".join(f"(?{'i' if p.flags & re.IGNORECASE else '-i'}:{p.pattern})" for p in patterns))
    findings: list[Finding] = []
    for name in discover(root):
        if name == TERMS_FILE.as_posix():
            continue
        try:
            text = (root / name).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = ""
        if combined.search(name) or combined.search(text):
            findings.extend(scan(name, text, patterns, snapshot))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--snapshot", action="store_true", help="check a public snapshot: no private-only allowances")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.snapshot and (root / INTERNALS).exists():
        print(f"{INTERNALS} must not exist in a public snapshot", file=sys.stderr)
        return 1
    findings = check(root, args.snapshot)
    if findings:
        print("\n".join(map(str, findings)), file=sys.stderr)
        return 1
    source = "built-in patterns only" if not (root / TERMS_FILE).is_file() else f"{TERMS_FILE} and built-in patterns"
    print(f"No private terms or identifiers outside {INTERNALS} ({source}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
