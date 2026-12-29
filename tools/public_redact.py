"""Redact organisation-specific identifiers from evidence JSON inside a public snapshot (`make public-snapshot`).

Raw evidence is never edited in the private repository. The snapshot replaces only identifiers that are not needed to
read a measurement: personal host names, the managed-identity client ID, the generated domain of a real Container Apps
environment, the names of deployed Azure resources, and `requirements` entries that are not product requirements. The
accelerator's case-study copies receive the same replacements, so they stay byte-identical to their sources, and
`PROVENANCE.json` is re-hashed in the format `tools/accelerator_eval.py` writes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

EVIDENCE = ("docs/evidence/*.json", "docs/evidence/*/*.json", "accelerator/evidence/case-study/EV-*.json")
PROVENANCE = Path("accelerator/evidence/case-study/PROVENANCE.json")
RULES = (
    (re.compile(r"(?<![\w-])[A-Za-z0-9][\w-]*\.local\b"), "redacted-host"),
    (re.compile(r'("azure_client_id"\s*:\s*")[0-9a-f-]{36}(")'), r"\g<1>00000000-0000-0000-0000-000000000000\g<2>"),
    (re.compile(r"\b[a-z]+-[0-9a-f]{8}(?=\.[a-z0-9]+\.azurecontainerapps\.io\b)"), "redacted-env"),
    (re.compile(r"\bcr[a-z0-9]+(?=\.azurecr\.io\b)"), "redacted-registry"),
    (re.compile(r"\b(?:[0-9a-f]{6}-)?cap6(?:-\d{6})?\b"), "redacted-env"),
)
REQUIREMENTS = re.compile(r'"requirements"\s*:\s*\[[^\]]*\]')
CRITERION = re.compile(r',\s*"[A-D][1-7]"')


def redact_text(text: str) -> str:
    for pattern, replacement in RULES:
        text = pattern.sub(replacement, text)
    return REQUIREMENTS.sub(lambda match: CRITERION.sub("", match[0]), text)


def rehash_provenance(root: Path) -> None:
    path = root / PROVENANCE
    provenance = json.loads(path.read_text(encoding="utf-8"))
    for name, meta in provenance["files"].items():
        meta["sha256"] = hashlib.sha256((path.parent / name).read_bytes()).hexdigest()
    path.write_text(json.dumps(provenance, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def redact(root: Path) -> list[str]:
    changed: list[str] = []
    for path in sorted({p for glob in EVIDENCE for p in root.glob(glob)}):
        text = path.read_text(encoding="utf-8")
        new = redact_text(text)
        if new != text:
            json.loads(new)
            path.write_text(new, encoding="utf-8")
            changed.append(path.relative_to(root).as_posix())
    if (root / PROVENANCE).is_file():
        rehash_provenance(root)
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path, help="snapshot directory (never this repository)")
    args = parser.parse_args(argv)
    if (args.root / "docs" / "internals").exists():
        parser.error("refusing to redact a tree that still contains docs/internals/ (raw evidence is never edited)")
    for name in redact(args.root.resolve()):
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
