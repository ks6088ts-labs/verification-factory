"""Collect one Job execution's evidence from Log Analytics without mixing executions or accepting partial files.

The evaluation Job prints gzip+base64 `EVCHUNK` lines; the probe and restore Jobs print one JSON line (`--json-line`).
Without an output directory, files go to the open evidence run (scripts/evidence_run.py) and are recorded in run.json.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_run

EVIDENCE_NAME = re.compile(r"EV-[A-Za-z0-9_.-]+")
JSON_LINE_STEPS = {"EV-ACCESS-CLOUD": "probe", "EV-RESTORE": "restore"}


def reassemble(rows: list[list[str]], execution: str | None = None) -> tuple[str, dict[str, bytes]]:
    source, selected = _select(rows, execution)
    chunks: dict[str, dict[int, str]] = {}
    totals: dict[str, int] = {}
    for _, _, line in selected:
        marker, name, position, data = line.split(" ", 3)
        if marker != "EVCHUNK" or not re.fullmatch(r"EV-[A-Za-z0-9_.-]+\.json", name):
            raise ValueError("invalid evidence filename or marker")
        index, total = (int(value) for value in position.split("/"))
        if not 1 <= index <= total <= 10_000:
            raise ValueError(f"invalid chunk position: {name}")
        if name in totals and totals[name] != total:
            raise ValueError(f"conflicting chunk counts: {name}")
        totals[name] = total
        parts = chunks.setdefault(name, {})
        data = data.strip()
        if index in parts and parts[index] != data:
            raise ValueError(f"conflicting duplicate chunk: {name}:{index}")
        parts[index] = data
    files = {}
    for name, parts in chunks.items():
        if len(parts) != totals[name]:
            raise ValueError(f"incomplete evidence: {name} {len(parts)}/{totals[name]}")
        raw = gzip.decompress(base64.b64decode("".join(parts[index] for index in range(1, totals[name] + 1)), validate=True))
        document = json.loads(raw)
        if not isinstance(document, dict) or not document.get("evidence_id") or not document.get("captured_at"):
            raise ValueError(f"missing evidence identity or capture time: {name}")
        files[name] = raw
    return source, files


def _select(rows: list[list[str]], execution: str | None) -> tuple[str, list[list[str]]]:
    selected = [row for row in rows if execution is None or row[1] == execution or row[1].startswith(execution + "-")]
    sources = {row[1] for row in selected}
    if not sources or "" in sources:
        raise ValueError("no evidence with a known execution replica")
    if len(sources) != 1:
        raise ValueError("multiple replicas; select one with --execution: " + ", ".join(sorted(sources)))
    return next(iter(sources)), selected


def single_json_line(rows: list[list[str]], execution: str) -> tuple[str, dict[str, bytes]]:
    """Exactly one evidence JSON line from one replica; identical duplicate deliveries are tolerated."""
    source, selected = _select(rows, execution)
    lines = {row[2].strip() for row in selected}
    if len(lines) != 1:
        raise ValueError(f"expected exactly one evidence line from {source}, got {len(lines)}")
    document = json.loads(next(iter(lines)))
    if not isinstance(document, dict) or not EVIDENCE_NAME.fullmatch(str(document.get("evidence_id", ""))) or not document.get("captured_at"):
        raise ValueError("missing evidence identity or capture time")
    return source, {f"{document['evidence_id']}.json": (json.dumps(document, indent=1, ensure_ascii=False) + "\n").encode()}


def query_rows(marker: str, hours: float) -> list[list[str]]:
    """Console lines of every Job that start with ``marker``, oldest first."""
    workspace = subprocess.check_output(["azd", "env", "get-value", "LOG_ANALYTICS_WORKSPACE_ID"], text=True).strip()
    token = subprocess.check_output(["az", "account", "get-access-token", "--resource", "https://api.loganalytics.io", "--query", "accessToken", "-o", "tsv"], text=True).strip()
    query = f"ContainerAppConsoleLogs_CL | where TimeGenerated > ago({hours}h) | where Log_s startswith '{marker}' | project TimeGenerated, ContainerGroupName_s, Log_s | order by TimeGenerated asc"
    response = httpx.post(f"https://api.loganalytics.io/v1/workspaces/{workspace}/query", json={"query": query}, headers={"Authorization": f"Bearer {token}"}, timeout=300)
    response.raise_for_status()
    result = response.json()
    if result.get("error"):
        raise ValueError("Log Analytics returned incomplete query results")
    return result["tables"][0]["rows"]


def write_evidence(out: Path, files: dict[str, bytes], source: str, step: str) -> None:
    evidence_run.refuse_overwrite(out, files)
    out.mkdir(parents=True, exist_ok=True)
    print(f"source replica: {source}")
    for name, raw in files.items():
        (out / name).write_bytes(raw)
        print(f"wrote {out / name} ({len(raw)} bytes)")
    if evidence_run.is_run(out):
        entry = evidence_run.record_step(out, step, files=list(files), execution=source)
        print(f"recorded step {step}: {entry['verdict']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", nargs="?", type=Path, help="output directory (default: the open evidence run)")
    parser.add_argument("hours", nargs="?", type=float, default=6)
    parser.add_argument("--execution", help="Exact execution name or replica name from ContainerGroupName_s")
    parser.add_argument("--json-line", action="store_true", help="collect the one-line JSON evidence of a probe or restore Job execution")
    parser.add_argument("--step", help="step name in run.json (default: eval, probe or restore)")
    args = parser.parse_args()
    if not math.isfinite(args.hours) or args.hours <= 0:
        parser.error("hours must be a positive finite number")
    if args.json_line and not args.execution:
        parser.error("--json-line requires --execution")
    out = args.out or evidence_run.require_current_run()
    rows = query_rows('{"evidence_id"' if args.json_line else "EVCHUNK ", args.hours)
    if args.json_line:
        source, files = single_json_line(rows, args.execution)
        step = args.step or JSON_LINE_STEPS.get(next(iter(files)).removesuffix(".json"), "ops")
    else:
        source, files = reassemble(rows, args.execution)
        step = args.step or "eval"
    write_evidence(out, files, source, step)


if __name__ == "__main__":
    main()
