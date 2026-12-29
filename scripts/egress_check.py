"""Attribute blocked Internet egress to the network rule, not to an unreachable host (EV-EGRESS).

A connection that times out does not say why. This check runs the same probe three times: with the deny rule in force,
with a temporary rule that allows only the probed addresses on TCP 443, and with that rule removed again. Only the
sequence blocked -> connected -> blocked shows that the rule is the cause. The temporary rule is always removed.

    uv run python scripts/egress_check.py            # writes EV-EGRESS.json into the open evidence run
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence_run
import fetch_evidence
import start_job

RULE = "allow-egress-check"
PRIORITY = "3990"  # just before deny-internet (4000)
SETTLE_SECONDS = 60


def azd(key: str) -> str:
    return subprocess.run(["azd", "env", "get-value", key], capture_output=True, text=True, check=True).stdout.strip()


def judge(phases: dict[str, dict[str, Any]]) -> str:
    """pass: only the allow rule opens the path. fail: something connected under deny. Otherwise not decided."""

    def connected(phase: str) -> set[str]:
        return {a["address"] for a in phases[phase]["attempts"] if a["result"] == "connected"}

    if set(phases) != {"deny", "allow", "deny-again"} or not all(p["attempts"] for p in phases.values()):
        return "Incomplete"
    if connected("deny") or connected("deny-again"):
        return "fail"
    tested = [{a["address"] for a in phases[p]["attempts"]} for p in ("deny", "allow", "deny-again")]
    # The addresses that opened must be the same ones that were blocked before and after.
    opened = connected("allow")
    return "pass" if opened and opened <= tested[0] and opened <= tested[2] else "Incomplete"


def probe(job: str, host: str, phase: str) -> dict[str, Any]:
    execution = start_job.start(job, ["probe", "egress", "--host", host, "--phase", phase])
    status = start_job.wait(job, execution, 10)
    if status != "Succeeded":
        raise SystemExit(f"{execution}: {status}")
    for _ in range(40):  # ingestion into Log Analytics takes minutes
        rows = [r for r in fetch_evidence.query_rows('{"evidence_id"', 1) if r[1].startswith(f"{execution}-")]
        if rows:
            _, files = fetch_evidence.single_json_line(rows, execution)
            return {**json.loads(next(iter(files.values()))), "execution": execution}
        time.sleep(15)
    raise SystemExit(f"no output from {execution}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="example.com")
    options = parser.parse_args()
    out = evidence_run.require_current_run()
    evidence_run.refuse_overwrite(out, ["EV-EGRESS.json"])
    group, nsg, job = azd("AZURE_RESOURCE_GROUP"), azd("CONTAINER_APPS_NSG"), azd("PROBE_JOB")
    target = ["-g", group, "--nsg-name", nsg]
    deny = start_job.az("network", "nsg", "rule", "show", *target, "-n", "deny-internet")
    phases = {"deny": probe(job, options.host, "deny")}
    addresses = [a["address"] for a in phases["deny"]["attempts"]]
    try:
        start_job.az(
            *("network", "nsg", "rule", "create", *target, "-n", RULE, "--priority", PRIORITY, "--direction", "Outbound", "--access", "Allow", "--protocol", "Tcp"),
            *("--destination-port-ranges", "443", "--destination-address-prefixes", *addresses),
        )
        time.sleep(SETTLE_SECONDS)
        phases["allow"] = probe(job, options.host, "allow")
    finally:
        start_job.az("network", "nsg", "rule", "delete", *target, "-n", RULE)
        remaining = [r["name"] for r in start_job.az("network", "nsg", "rule", "list", *target) if r["name"] == RULE]
        print(f"temporary rule removed: {not remaining}")
    time.sleep(SETTLE_SECONDS)
    phases["deny-again"] = probe(job, options.host, "deny-again")
    record = {
        "evidence_id": "EV-EGRESS",
        "requirements": ["NFR-01", "HG-RES"],
        "purpose": "Outbound Internet access from the Container Apps subnet is blocked by the network rule",
        "captured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": "azure",
        "method": "same probe with the deny rule, with a temporary allow rule for the same addresses, and with that rule removed",
        "deny_rule": {k: deny.get(k) for k in ("name", "priority", "access", "direction", "destinationAddressPrefix", "destinationPortRange")},
        "temporary_rule": {"name": RULE, "priority": int(PRIORITY), "destinations": addresses, "port": 443, "removed": not remaining},
        "phases": phases,
        "limitations": ["one host, IPv4 and TCP 443 only", "service tags that the network rules allow on purpose are not tested"],
        "verdict": judge(phases),
    }
    (out / "EV-EGRESS.json").write_text(json.dumps(record, indent=1) + "\n")
    entry = evidence_run.record_step(out, "egress", files=["EV-EGRESS.json"])
    print(f"recorded step egress: {entry['verdict']}")


if __name__ == "__main__":
    main()
