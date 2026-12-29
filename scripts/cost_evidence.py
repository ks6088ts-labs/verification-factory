"""Record what the selected environment was billed per full day and service (EV-COST), from Azure Cost Management.

List-price estimates leave out what nobody expected. This reads the bill instead. Only completed UTC days are kept, and
the most recent day can still grow, because usage reaches the bill with a delay.

    uv run python scripts/cost_evidence.py --days 3      # writes EV-COST.json into the open evidence run
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_run
import start_job

API = "2023-11-01"


def by_day(rows: list[list[Any]], today: date) -> dict[str, dict[str, float]]:
    """Cost Management rows (cost, yyyymmdd, service, currency) as day -> service -> cost, without unfinished days."""
    if len({row[3] for row in rows}) > 1:
        raise ValueError("more than one currency")
    days: dict[str, dict[str, float]] = defaultdict(dict)
    for cost, day, service, _ in rows:
        iso = f"{str(day)[:4]}-{str(day)[4:6]}-{str(day)[6:]}"
        if iso < today.isoformat():
            days[iso][service] = round(float(cost), 4)
    return dict(sorted(days.items()))


def query(group_id: str, start: date, end: date) -> list[list[Any]]:
    body = {
        "type": "ActualCost",
        "timeframe": "Custom",
        "timePeriod": {"from": f"{start}T00:00:00Z", "to": f"{end}T23:59:59Z"},
        "dataset": {"granularity": "Daily", "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}}, "grouping": [{"type": "Dimension", "name": "ServiceName"}]},
    }
    url = f"https://management.azure.com{group_id}/providers/Microsoft.CostManagement/query?api-version={API}"
    for attempt in range(8):  # this API throttles per tenant
        try:
            return start_job.az("rest", "--method", "post", "--url", url, "--body", json.dumps(body))["properties"]["rows"]
        except subprocess.CalledProcessError as exc:
            if "429" not in (exc.stderr or "") or attempt == 7:
                raise SystemExit((exc.stderr or "cost query failed")[:300]) from exc
            time.sleep(30)
    raise AssertionError


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=7)
    options = parser.parse_args()
    out = evidence_run.require_current_run()
    evidence_run.refuse_overwrite(out, ["EV-COST.json"])
    today = datetime.now(UTC).date()
    group = start_job.az("group", "show", "-n", start_job.resource_group())
    rows = query(group["id"], today - timedelta(days=options.days), today)
    days = by_day(rows, today)
    record = {
        "evidence_id": "EV-COST",
        "requirements": ["US-20"],
        "purpose": "Billed cost of the reference environment per day and service",
        "captured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": "azure",
        "resource_group": group["name"],
        "currency": rows[0][3] if rows else None,
        "days": {day: {"total": round(sum(services.values()), 2), "services": services} for day, services in days.items()},
        "limitations": [
            "one environment with two fictional banks; no operating labour, support or tax",
            "the first day includes deployment, and the last day may still grow",
            "Microsoft Defender for Cloud plans were enabled for the whole subscription outside this project",
        ],
        "verdict": "measured" if days else "Incomplete",
    }
    (out / "EV-COST.json").write_text(json.dumps(record, indent=1) + "\n")
    print(f"recorded step cost: {evidence_run.record_step(out, 'cost', files=['EV-COST.json'])['verdict']}")


if __name__ == "__main__":
    main()
