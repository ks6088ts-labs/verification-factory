"""Append-only cloud verification runs: docs/evidence/runs/<YYYYMMDDTHHMMSSZ>-<azd env>/ with a run.json manifest.

Each run directory holds the raw EV-*.json files written by cloud_e2e.py and fetch_evidence.py, unedited, plus a
manifest recording the git commit, deployed images, Job executions, file digests and per-step verdicts. The overall
verdict is computed deterministically: any failure is `fail`, a missing or undetermined step is `Incomplete`.
Run directories are git-ignored local history; only results promoted to docs/evidence/azure/ are committed.

    RUN=$(uv run python scripts/evidence_run.py new)      # prints the new run directory
    uv run python scripts/evidence_run.py record "$RUN" --step pitr --verdict measured --data '{"seconds": 85}'
    uv run python scripts/evidence_run.py finalize "$RUN" # prints the verdict; exit 1 unless pass
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = "evidence-run/1"
MANIFEST = "run.json"
ROOT = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "runs"
REPO = ROOT.parents[2]
DEFAULT_STEPS = ("e2e", "probe", "eval", "restore")
VERDICTS = ("pass", "fail", "Incomplete", "measured")
ENV_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")
RUN_ID = re.compile(r"(\d{8}T\d{6}Z)-([A-Za-z0-9][A-Za-z0-9-]*)")


def _now(now: datetime | None = None) -> datetime:
    return (now or datetime.now(UTC)).astimezone(UTC)


def _iso(now: datetime) -> str:
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def _azd(key: str) -> str:
    """azd prints "key not found" to stdout with exit 1, so a failure means the value is absent."""
    try:
        return subprocess.run(["azd", "env", "get-value", key], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def run_id(now: datetime, env: str) -> str:
    if not ENV_NAME.fullmatch(env):
        raise ValueError(f"invalid azd environment name: {env!r}")
    return f"{_now(now).strftime('%Y%m%dT%H%M%SZ')}-{env}"


def load(run_dir: Path) -> dict[str, Any]:
    manifest = json.loads((run_dir / MANIFEST).read_text(encoding="utf-8"))
    if manifest.get("schema") != SCHEMA:
        raise ValueError(f"{run_dir}: not an {SCHEMA} manifest")
    return manifest


def _save(run_dir: Path, manifest: dict[str, Any]) -> None:
    temporary = run_dir / (MANIFEST + ".tmp")
    temporary.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(run_dir / MANIFEST)


def is_run(path: Path) -> bool:
    return (path / MANIFEST).is_file()


def create_run(root: Path = ROOT, env: str | None = None, *, expect: Iterable[str] = DEFAULT_STEPS, now: datetime | None = None) -> Path:
    env = env or _azd("AZURE_ENV_NAME")
    if not env:
        raise SystemExit("no azd environment selected; run azd env select <env> or pass --env")
    created = _now(now)
    run_dir = root / run_id(created, env)
    run_dir.mkdir(parents=True, exist_ok=False)
    commit = _git("rev-parse", "HEAD")
    # Earlier untracked runs must not mark the code as modified.
    excluded = [f":(exclude){root.resolve().relative_to(REPO)}"] if root.resolve().is_relative_to(REPO) else []
    status = _git("status", "--porcelain", "--", ".", *excluded)
    manifest = {
        "schema": SCHEMA,
        "run_id": run_dir.name,
        "azd_env": env,
        "created_at": _iso(created),
        "completed_at": None,
        "git": {"commit": commit or None, "dirty": bool(status) if commit else None},
        "deployment": {
            "resource_group": _azd("AZURE_RESOURCE_GROUP") or None,
            "location": _azd("AZURE_LOCATION") or None,
            "app_image": _azd("SERVICE_APP_IMAGE_NAME") or None,
            "oracle_image": _azd("SERVICE_ORACLE_IMAGE_NAME") or None,
        },
        "expected_steps": list(expect),
        "steps": [],
        "verdict": None,
    }
    _save(run_dir, manifest)
    return run_dir


def current_run(root: Path = ROOT, env: str | None = None) -> Path | None:
    """The latest unfinalized run of the selected azd environment; EVIDENCE_RUN overrides the lookup."""
    override = os.environ.get("EVIDENCE_RUN")
    if override:
        path = Path(override)
        if not is_run(path):
            raise SystemExit(f"EVIDENCE_RUN={override} is not a run directory")
        return path
    env = env or _azd("AZURE_ENV_NAME")
    candidates = []
    for path in root.glob("*") if root.is_dir() else ():
        match = RUN_ID.fullmatch(path.name)
        if match and match.group(2) == env and is_run(path) and load(path).get("completed_at") is None:
            candidates.append(path)
    return max(candidates, key=lambda path: path.name) if candidates else None


def require_current_run(root: Path = ROOT, env: str | None = None) -> Path:
    run_dir = current_run(root, env)
    if run_dir is None:
        raise SystemExit("no open evidence run; create one with: RUN=$(uv run python scripts/evidence_run.py new)")
    return run_dir


def combine(verdicts: Iterable[str | None]) -> str:
    """fail dominates; anything undetermined is Incomplete; `measured` alone neither passes nor fails."""
    values = list(verdicts)
    if "fail" in values:
        return "fail"
    if not values or any(value not in ("pass", "measured") for value in values):
        return "Incomplete"
    return "pass" if "pass" in values else "measured"


def _file_record(run_dir: Path, name: str) -> dict[str, Any]:
    raw = (run_dir / name).read_bytes()
    document = json.loads(raw)
    return {"verdict": document.get("verdict") if isinstance(document, dict) else None, "sha256": hashlib.sha256(raw).hexdigest()}


def record_step(
    run_dir: Path,
    step: str,
    *,
    files: Iterable[str] = (),
    execution: str | None = None,
    verdict: str | None = None,
    data: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    manifest = load(run_dir)
    if manifest.get("completed_at"):
        raise SystemExit(f"{run_dir.name} is finalized; start a new run")
    names = list(files)
    if names and verdict is not None:
        raise ValueError("a step with evidence files takes its verdict from the files")
    if verdict is not None and verdict not in VERDICTS:
        raise ValueError(f"verdict must be one of {VERDICTS}")
    records = {name: _file_record(run_dir, name) for name in names}
    entry = {
        "step": step,
        "recorded_at": _iso(_now(now)),
        "execution": execution,
        "files": records,
        "verdict": combine(record["verdict"] for record in records.values()) if records else (verdict or "Incomplete"),
        "data": data or {},
    }
    manifest["steps"].append(entry)
    _save(run_dir, manifest)
    return entry


def aggregate_verdict(expected: Iterable[str], steps: list[dict[str, Any]]) -> str:
    """The latest attempt of each step counts; earlier attempts stay in the manifest. A missing expected step is Incomplete."""
    latest: dict[str, str] = {}
    for entry in steps:
        latest[entry["step"]] = entry["verdict"]
    expected = list(expected)
    verdicts = [latest.get(name, "Incomplete") for name in expected] + [value for name, value in latest.items() if name not in expected]
    result = combine(verdicts)
    return "Incomplete" if result == "measured" else result


def finalize_run(run_dir: Path, *, now: datetime | None = None) -> str:
    manifest = load(run_dir)
    if manifest.get("completed_at"):
        raise SystemExit(f"{run_dir.name} is already finalized")
    for entry in manifest["steps"]:
        for name, recorded in entry["files"].items():
            if _file_record(run_dir, name) != recorded:
                raise SystemExit(f"{name} changed after it was recorded in step {entry['step']}")
    manifest["verdict"] = aggregate_verdict(manifest["expected_steps"], manifest["steps"])
    manifest["completed_at"] = _iso(_now(now))
    _save(run_dir, manifest)
    return manifest["verdict"]


def refuse_overwrite(run_dir: Path, names: Iterable[str]) -> None:
    if is_run(run_dir):
        existing = sorted(name for name in names if (run_dir / name).exists())
        if existing:
            raise SystemExit(f"{run_dir.name} already has {', '.join(existing)}; runs are append-only, start a new run for a retry")


def _display(path: Path) -> str:
    return os.path.relpath(path) if path.resolve().is_relative_to(Path.cwd()) else str(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("new", help="create a run directory and print its path")
    new.add_argument("--env", help="azd environment name (default: the selected one)")
    new.add_argument("--root", type=Path, default=ROOT)
    new.add_argument("--expect", default=",".join(DEFAULT_STEPS), help="comma-separated steps that must be recorded")
    current = commands.add_parser("current", help="print the latest open run of the selected azd environment")
    current.add_argument("--env")
    current.add_argument("--root", type=Path, default=ROOT)
    record = commands.add_parser("record", help="append an operator observation, e.g. a PITR measurement or a Job that produced no evidence")
    record.add_argument("run", type=Path)
    record.add_argument("--step", required=True)
    record.add_argument("--file", action="append", default=[], help="evidence file already in the run directory")
    record.add_argument("--execution")
    record.add_argument("--verdict", choices=VERDICTS)
    record.add_argument("--data", type=json.loads, default=None, help="JSON object with scalar observations")
    finalize = commands.add_parser("finalize", help="close the run and compute its verdict (exit 1 unless pass)")
    finalize.add_argument("run", type=Path)
    args = parser.parse_args(argv)
    if args.command == "new":
        expect = [name.strip() for name in args.expect.split(",") if name.strip()]
        print(_display(create_run(args.root, args.env, expect=expect)))
        return 0
    if args.command == "current":
        run_dir = current_run(args.root, args.env)
        if run_dir is None:
            print("no open evidence run", file=sys.stderr)
            return 1
        print(_display(run_dir))
        return 0
    if args.command == "record":
        if args.data is not None and not isinstance(args.data, dict):
            parser.error("--data must be a JSON object")
        entry = record_step(args.run, args.step, files=args.file, execution=args.execution, verdict=args.verdict, data=args.data)
        print(f"{args.step}: {entry['verdict']}")
        return 0
    verdict = finalize_run(args.run)
    print(verdict)
    return 0 if verdict == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
