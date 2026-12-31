"""Start a Container Apps Job, optionally with other arguments, and print the execution name.

The Job's own template (image, identity, environment, size) is kept; only the container arguments of this one execution
change, and the variables given with --env. Use it for measurements that share the evaluation or probe Job (docs/validation.md, section 11).

    uv run python scripts/start_job.py "$(azd env get-value EVAL_JOB)" --wait -- eval load --out /tmp/evidence
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from typing import Any

API = "2025-01-01"
ENDED = {"Succeeded", "Failed", "Stopped", "Degraded"}


def az(*args: str) -> Any:
    out = subprocess.run(["az", *args, "-o", "json"], capture_output=True, text=True, check=True).stdout
    return json.loads(out) if out.strip() else None


def resource_group() -> str:
    return subprocess.run(["azd", "env", "get-value", "AZURE_RESOURCE_GROUP"], capture_output=True, text=True, check=True).stdout.strip()


def execution_template(job: dict[str, Any], args: list[str], env: dict[str, str] | None = None) -> dict[str, Any]:
    containers = job["properties"]["template"]["containers"]
    if len(containers) != 1:
        raise ValueError("expected a Job with exactly one container")
    container = {**containers[0], **({"args": args} if args else {})}
    if env:
        container["env"] = [e for e in container.get("env") or [] if e["name"] not in env] + [{"name": k, "value": v} for k, v in env.items()]
    return {"containers": [container]}


def start(name: str, args: list[str], env: dict[str, str] | None = None) -> str:
    group = resource_group()
    job = az("containerapp", "job", "show", "-g", group, "-n", name)
    body = json.dumps(execution_template(job, args, env))
    return az("rest", "--method", "post", "--url", f"https://management.azure.com{job['id']}/start?api-version={API}", "--body", body)["name"]


def wait(name: str, execution: str, minutes: float) -> str:
    deadline = time.monotonic() + minutes * 60
    while time.monotonic() < deadline:
        status = az("containerapp", "job", "execution", "show", "-g", resource_group(), "-n", name, "--job-execution-name", execution)["properties"]["status"]
        if status in ENDED:
            return status
        time.sleep(15)
    return "TimedOut"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("job")
    parser.add_argument("--wait", action="store_true", help="wait for the end; exit 1 unless it succeeded")
    parser.add_argument("--minutes", type=float, default=120)
    parser.add_argument("--env", action="append", default=[], metavar="NAME=VALUE", help="replace one environment variable for this execution only")
    parser.add_argument("args", nargs="*", help="container arguments, after --")
    options = parser.parse_args()
    if any("=" not in item for item in options.env):
        parser.error("--env needs NAME=VALUE")
    execution = start(options.job, options.args, dict(item.split("=", 1) for item in options.env))
    print(execution, flush=True)
    if options.wait:
        status = wait(options.job, execution, options.minutes)
        print(f"{execution}: {status}", file=sys.stderr)
        raise SystemExit(0 if status == "Succeeded" else 1)


if __name__ == "__main__":
    main()
