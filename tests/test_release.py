from __future__ import annotations

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import cost_evidence  # noqa: E402
import egress_check  # noqa: E402
import start_job  # noqa: E402

OLD, NEW = "sha256:" + "a" * 64, "sha256:" + "b" * 64
STUB = r"""
import json, os, sys
from pathlib import Path
root = Path(os.environ["STUB_ROOT"]); state_path = root / "state.json"; state = json.loads(state_path.read_text())
tool, args = Path(sys.argv[0]).name, sys.argv[1:]
option = lambda name: args[args.index(name) + 1] if name in args else ""
if tool == "azd":
    value = state["env"].get(args[2]); print(value or "ERROR: key not found"); sys.exit(0 if value else 1)
if tool == "curl":
    print(state["healthz"] if args[-1].endswith("/healthz") else state["anonymous"], end=""); sys.exit()
if tool == "sleep":
    sys.exit()
name, query = option("-n"), option("--query")
if args[:3] == ["acr", "repository", "show"]:
    print(state["digests"][option("--image").rsplit(":", 1)[1]])
elif "update" in args:
    state["images"][name] = option("--image"); state["updated"].append(name); state_path.write_text(json.dumps(state))
elif "revision" in args:
    print(state["health"])
elif "latestRevisionName" in query:
    print("rev\nrev")
else:
    print(state["images"][name])
"""


class Release:
    def __init__(self, root: Path) -> None:
        self.root = root
        image = "acr1.example.invalid/{}:azd-deploy-{}"
        self.state = {
            "env": {
                "AZURE_RESOURCE_GROUP": "rg",
                "AZURE_CONTAINER_REGISTRY_NAME": "acr1",
                "APP_CONTAINER_APPS": "portal monitor",
                "ORACLE_CONTAINER_APPS": "oracle",
                "APP_JOBS": "worker",
                "ORACLE_IMAGE_JOBS": "eval",
                **{f"{k}_PORTAL_URL": f"https://{k.lower()}.example.invalid" for k in ("BANK_A", "BANK_B", "FED")},
            },
            "images": {n: image.format("oracle" if n in ("oracle", "eval") else "app", 1) for n in ("portal", "monitor", "oracle", "worker", "eval")},
            "digests": {"azd-deploy-1": OLD, "azd-deploy-2": NEW},
            "health": "Healthy",
            "healthz": "200",
            "anonymous": "401",
            "updated": [],
        }

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        (self.root / "state.json").write_text(json.dumps(self.state))
        env = {"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "STUB_ROOT": str(self.root)}
        result = subprocess.run(["/bin/sh", str(REPO / "scripts/azd/release.sh"), *args], cwd=self.root, env=env, capture_output=True, text=True, timeout=60)
        self.state = json.loads((self.root / "state.json").read_text())
        return result


@pytest.fixture
def release(tmp_path: Path) -> Release:
    (tmp_path / "bin").mkdir()
    for tool in ("az", "azd", "curl", "sleep"):
        executable = tmp_path / "bin" / tool
        executable.write_text(f"#!{sys.executable}\n{STUB}")
        executable.chmod(0o700)
    return Release(tmp_path)


def test_rollback_restores_the_recorded_digest_of_every_app_and_job(release: Release):
    assert release.run("snapshot", "previous.txt").returncode == 0
    for name, image in release.state["images"].items():
        release.state["images"][name] = image.replace("deploy-1", "deploy-2")
    result = release.run("rollback", "previous.txt")
    assert result.returncode == 0, result.stderr
    assert set(release.state["updated"]) == {"portal", "monitor", "oracle", "worker", "eval"}
    assert {image.rsplit("@", 1)[1] for image in release.state["images"].values()} == {OLD}


@pytest.mark.parametrize(
    "line",
    [
        "app portal acr1.example.invalid/app:azd-deploy-1",  # a tag can point to another image by now
        f"app portal other.example.invalid/app@{OLD}",
        f"app someone-else acr1.example.invalid/app@{OLD}",
    ],
)
def test_invalid_snapshot_changes_nothing(release: Release, line: str):
    (release.root / "previous.txt").write_text(f"app monitor acr1.example.invalid/app@{OLD}\n{line}\n")
    assert release.run("rollback", "previous.txt").returncode == 1
    assert release.state["updated"] == []


def test_a_placeholder_image_is_not_recorded_as_a_release(release: Release):
    release.state["images"]["portal"] = "mcr.example.invalid/helloworld:latest"
    assert release.run("snapshot", "previous.txt").returncode == 1
    assert not (release.root / "previous.txt").exists()


@pytest.mark.parametrize(("key", "value"), [("health", "Unhealthy"), ("healthz", "503"), ("anonymous", "200")])
def test_verification_fails_for_an_unhealthy_or_open_release(release: Release, key: str, value: str):
    assert release.run("verify").returncode == 0
    release.state[key] = value
    assert release.run("verify").returncode == 1


def test_verification_fails_when_apps_of_one_group_run_different_images(release: Release):
    release.state["images"]["monitor"] = "acr1.example.invalid/app:azd-deploy-2"
    assert release.run("verify").returncode == 1


def test_job_execution_changes_arguments_and_nothing_else():
    container = {"name": "eval", "image": "i", "args": ["eval", "all"], "env": [{"name": "A", "value": "1"}]}
    job = {"properties": {"template": {"containers": [container]}}}
    assert start_job.execution_template(job, ["eval", "load"]) == {"containers": [{**container, "args": ["eval", "load"]}]}
    assert start_job.execution_template(job, []) == {"containers": [container]}
    env = [{"name": "KEEP", "value": "1"}, {"name": "MODELS", "value": "a"}]
    replaced = start_job.execution_template({"properties": {"template": {"containers": [{**container, "env": env}]}}}, [], {"MODELS": "a,b"})
    assert replaced["containers"][0]["env"] == [{"name": "KEEP", "value": "1"}, {"name": "MODELS", "value": "a,b"}]


def _phase(**results: str) -> dict:
    return {"attempts": [{"address": address, "result": result} for address, result in results.items()]}


@pytest.mark.parametrize(
    ("deny", "allow", "again", "verdict"),
    [
        ("timeout", "connected", "timeout", "pass"),
        ("timeout", "timeout", "timeout", "Incomplete"),  # the host may simply be unreachable
        ("connected", "connected", "timeout", "fail"),
        ("timeout", "connected", "connected", "fail"),
    ],
)
def test_egress_denial_needs_the_rule_to_make_the_difference(deny, allow, again, verdict):
    assert egress_check.judge({"deny": _phase(a=deny), "allow": _phase(a=allow), "deny-again": _phase(a=again)}) == verdict


def test_egress_denial_is_undecided_when_another_address_opened():
    assert egress_check.judge({"deny": _phase(a="timeout"), "allow": _phase(b="connected"), "deny-again": _phase(b="timeout")}) == "Incomplete"


def test_cost_record_leaves_out_the_unfinished_day_and_refuses_mixed_currencies():
    rows = [[1.5, 20261226, "SQL", "USD"], [2.0, 20261226, "Logs", "USD"], [0.4, 20261227, "SQL", "USD"]]
    assert cost_evidence.by_day(rows, date(2026, 12, 27)) == {"2026-12-26": {"SQL": 1.5, "Logs": 2.0}}
    with pytest.raises(ValueError, match="currency"):
        cost_evidence.by_day([*rows, [1.0, 20261226, "SQL", "JPY"]], date(2026, 12, 27))
