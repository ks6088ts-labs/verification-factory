from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

STUB = r"""
import json
import os
import sys
from pathlib import Path

root = Path(os.environ["STUB_ROOT"])
config_path = root / "stub.json"
config = json.loads(config_path.read_text())
tool = Path(sys.argv[0]).name
args = sys.argv[1:]
with (root / "calls.jsonl").open("a") as log:
    log.write(json.dumps([tool, *args]) + "\n")

def save():
    config_path.write_text(json.dumps(config))

def option(name):
    return args[args.index(name) + 1] if name in args else ""

def drop(path):
    config["objects"] = [o for o in config["objects"] if o != path]
    save()

if tool == "azd":
    if args[:2] == ["env", "get-value"]:
        if not config["env"].get(args[2]):
            print("key not found")
            sys.exit(1)
        print(config["env"][args[2]])
    else:
        sys.exit("unexpected azd command")
elif tool == "az":
    if args[:2] == ["account", "show"]:
        print("{}")
    elif args[:2] == ["group", "exists"]:
        print("true" if config["group_exists"] else "false")
    elif args[:1] == ["rest"]:
        url = option("--url")
        path = url.removeprefix("https://management.azure.com").split("?")[0]
        if config["error"]:
            print("ERROR: (AuthorizationFailed) synthetic", file=sys.stderr)
            sys.exit(1)
        if option("--method") == "delete":
            drop(path)
        elif path not in config["objects"]:
            print("ERROR: Not Found({\"error\":{\"code\":\"ResourceNotFound\"}})", file=sys.stderr)
            sys.exit(1)
    elif args[:2] == ["keyvault", "purge"]:
        drop(f"/subscriptions/{option('--subscription')}/providers/Microsoft.KeyVault/locations/{option('--location')}/deletedVaults/{option('-n')}")
    elif args[:3] == ["cognitiveservices", "account", "purge"]:
        drop(f"/subscriptions/{option('--subscription')}/providers/Microsoft.CognitiveServices/locations/{option('-l')}/resourceGroups/{option('-g')}/deletedAccounts/{option('-n')}")
    elif args[:3] == ["apim", "deletedservice", "purge"]:
        drop(f"/subscriptions/{option('--subscription')}/providers/Microsoft.ApiManagement/locations/{option('--location')}/deletedservices/{option('--service-name')}")
    elif args[:3] == ["ad", "app", "list"]:
        print("\n".join(config["apps"]))
    elif args[:3] == ["ad", "signed-in-user", "show"]:
        print("me")
    elif args[:4] == ["ad", "app", "owner", "list"]:
        print("me" if option("--id") in config["owned"] else "")
    elif args[:3] == ["ad", "app", "delete"]:
        config["apps"] = [a for a in config["apps"] if a != option("--id")]
        save()
    elif args[:3] == ["storage", "blob", "exists"]:
        print("true" if config["remote_state"] is not None else "false")
    elif args[:3] == ["storage", "blob", "download"]:
        Path(option("--file")).write_text(json.dumps(config["remote_state"], indent=2))
    elif args[:2] == ["resource", "show"]:
        if option("--ids") not in config["objects"]:
            print("ERROR: (ResourceNotFound) synthetic", file=sys.stderr)
            sys.exit(1)
        print("synthetic\tMicrosoft.Network/privateEndpoints\tFailed")
    elif args[:2] == ["resource", "delete"]:
        drop(option("--ids"))
    else:
        sys.exit("unexpected az command: " + " ".join(args))
else:
    sys.exit("unexpected tool")
"""

REPO = Path(__file__).resolve().parents[1]
SUB = "00000000-0000-0000-0000-000000000001"


def token(env_name: str, location: str = "japaneast") -> str:
    return hashlib.sha1(f"{SUB}-{env_name}-{location}".encode()).hexdigest()[:6]


@dataclass
class Harness:
    root: Path
    config: dict[str, object]

    @property
    def calls(self) -> list[list[str]]:
        log = self.root / "calls.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def run(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
        (self.root / "stub.json").write_text(json.dumps(self.config))
        result = subprocess.run(
            ["/bin/sh", str(self.root / "scripts/azd/leftovers.sh"), *args],
            cwd=self.root,
            env={"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "HOME": str(self.root), "STUB_ROOT": str(self.root)},
            input=stdin,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.config = json.loads((self.root / "stub.json").read_text())
        return result


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    scripts = tmp_path / "scripts/azd"
    scripts.mkdir(parents=True)
    shutil.copyfile(REPO / "scripts/azd/leftovers.sh", scripts / "leftovers.sh")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("az", "azd"):
        executable = bin_dir / tool
        executable.write_text(f"#!{sys.executable}\n{STUB}")
        executable.chmod(0o700)
    return Harness(
        tmp_path,
        {
            "env": {"AZURE_ENV_NAME": "synth", "AZURE_SUBSCRIPTION_ID": SUB, "AZURE_LOCATION": "japaneast"},
            "group_exists": False,
            "objects": [],
            "apps": [],
            "owned": [],
            "error": False,
            "remote_state": None,
        },
    )


def leftovers(env_name: str = "synth") -> dict[str, str]:
    t = token(env_name)
    name = env_name.lower()
    rg = f"/subscriptions/{SUB}/resourceGroups/rg-{name}"
    return {
        "policy": f"/subscriptions/{SUB}/providers/Microsoft.Authorization/policyDefinitions/deny-non-regional-model-deployments-{t}",
        "budget": f"{rg}/providers/Microsoft.Consumption/budgets/budget-{name}",
        "kv": f"/subscriptions/{SUB}/providers/Microsoft.KeyVault/locations/japaneast/deletedVaults/kv-banka-{t}-{name}",
        "ais": f"/subscriptions/{SUB}/providers/Microsoft.CognitiveServices/locations/japaneast/resourceGroups/rg-{name}/deletedAccounts/ais-{name}-{t}",
        "apim": f"/subscriptions/{SUB}/providers/Microsoft.ApiManagement/locations/japaneast/deletedservices/apim-{name}-{t}",
        "diag": f"{rg}/providers/Microsoft.Sql/servers/sql-{name}-fed-{t}/databases/federation/providers/Microsoft.Insights/diagnosticSettings/diag",
    }


def test_clean_environment_reports_none(harness: Harness):
    result = harness.run("check")
    assert result.returncode == 0, result.stderr
    assert f"none for synth (token {token('synth')}, rg-synth)" in result.stdout
    assert not any(call[1:3] in (["--method", "delete"], ["keyvault", "purge"]) for call in harness.calls)


def test_check_lists_leftovers_without_deleting(harness: Harness):
    harness.config["objects"] = list(leftovers().values())
    harness.config["apps"] = ["app-object-id"]
    harness.config["group_exists"] = True
    result = harness.run("check")
    assert result.returncode == 1
    for path in leftovers().values():
        assert path in result.stdout
    assert "resource-group" in result.stdout
    assert "app-synth-factory app-object-id" in result.stdout
    assert all(option != "delete" for call in harness.calls for option in call if call[:2] == ["az", "rest"])
    assert harness.config["objects"] == list(leftovers().values())


def test_purge_deletes_leftovers_but_keeps_resource_group_and_foreign_apps(harness: Harness):
    harness.config["objects"] = list(leftovers().values())
    harness.config["apps"] = ["mine", "theirs"]
    harness.config["owned"] = ["mine"]
    harness.config["group_exists"] = True
    result = harness.run("purge", "--yes")
    assert harness.config["objects"] == []
    assert harness.config["apps"] == ["theirs"]
    assert "kept rg-synth" in result.stdout
    assert "kept Entra application app-synth-factory (theirs)" in result.stdout
    assert harness.calls[[c[:3] for c in harness.calls].index(["az", "keyvault", "purge"])][:3] == ["az", "keyvault", "purge"]
    # The resource group and the foreign application still count, so the final check fails.
    assert result.returncode == 1
    assert "budget" not in result.stdout.split("does not track:")[-1]


def test_purge_asks_before_deleting(harness: Harness):
    harness.config["objects"] = [leftovers()["policy"]]
    result = harness.run("purge", stdin="n\n")
    assert result.returncode == 1
    assert "nothing deleted" in result.stderr
    assert harness.config["objects"] == [leftovers()["policy"]]


def test_purge_with_only_resource_group_and_no_leftovers_exits_cleanly(harness: Harness):
    result = harness.run("purge", "--yes")
    assert result.returncode == 0, result.stderr
    assert "none for synth" in result.stdout


def test_read_errors_stop_instead_of_reporting_absence(harness: Harness):
    harness.config["error"] = True
    result = harness.run("check")
    assert result.returncode == 1
    assert "AuthorizationFailed" in result.stderr
    assert "cannot read" in result.stderr
    assert "none for" not in result.stdout


def test_names_follow_terraform_normalisation_and_truncation(harness: Harness):
    harness.config["env"]["AZURE_ENV_NAME"] = "Cap6_Long-Env"  # type: ignore[index]
    t = token("Cap6_Long-Env")
    kv = f"kv-banka-{t}-cap6long-env"[:24]
    harness.config["objects"] = [
        f"/subscriptions/{SUB}/providers/Microsoft.KeyVault/locations/japaneast/deletedVaults/{kv}",
        f"/subscriptions/{SUB}/resourceGroups/rg-cap6long-env/providers/Microsoft.Consumption/budgets/budget-cap6long-env",
    ]
    result = harness.run("check")
    assert result.returncode == 1
    assert f"deletedVaults/{kv}\n" in result.stdout
    assert "budget-cap6long-env" in result.stdout


def test_requires_selected_environment(harness: Harness):
    harness.config["env"] = {}
    result = harness.run("check")
    assert result.returncode == 1
    assert "select an azd environment" in result.stderr


PE = f"/subscriptions/{SUB}/resourceGroups/rg-synth/providers/Microsoft.Network/privateEndpoints/pe-ais-synth"


def state_with(resource_id: str) -> dict[str, object]:
    instance = {"attributes": {"id": resource_id}}
    return {"version": 4, "resources": [{"mode": "managed", "type": "t", "name": "n", "instances": [instance]}]}


def test_delete_untracked_removes_a_resource_missing_from_local_state(harness: Harness):
    state = harness.root / ".azure/synth/infra/terraform.tfstate"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps(state_with(PE.replace("pe-ais", "pe-other")), indent=2))
    harness.config["objects"] = [PE]
    result = harness.run("delete-untracked", PE)
    assert result.returncode == 0, result.stderr
    assert harness.config["objects"] == []
    assert f"deleted untracked {PE}" in result.stdout


@pytest.mark.parametrize("remote", [False, True])
def test_delete_untracked_refuses_resources_in_state(harness: Harness, remote: bool):
    tracked = state_with(PE.replace("resourceGroups", "resourcegroups"))
    if remote:
        harness.config["env"]["TFSTATE_STORAGE_ACCOUNT"] = "stsynthetic"  # type: ignore[index]
        harness.config["remote_state"] = tracked
    else:
        state = harness.root / ".azure/synth/infra/terraform.tfstate"
        state.parent.mkdir(parents=True)
        state.write_text(json.dumps(tracked, indent=2))
    harness.config["objects"] = [PE]
    result = harness.run("delete-untracked", PE)
    assert result.returncode == 1
    assert "is tracked by the Terraform state" in result.stderr
    assert harness.config["objects"] == [PE]


@pytest.mark.parametrize(
    "resource_id",
    [
        f"/subscriptions/{SUB}/resourceGroups/rg-other/providers/Microsoft.Network/privateEndpoints/pe-ais-synth",
        f"/subscriptions/{SUB}/resourceGroups/rg-synth",
        "",
    ],
)
def test_delete_untracked_only_accepts_resources_of_this_environment(harness: Harness, resource_id: str):
    harness.config["objects"] = [resource_id]
    result = harness.run("delete-untracked", resource_id)
    assert result.returncode == 1
    assert harness.config["objects"] == [resource_id]


def state_of(*ids: str) -> dict[str, object]:
    instances = [{"attributes": {"id": i}} for i in ids]
    return {"version": 4, "resources": [{"mode": "managed", "type": "t", "name": "n", "instances": instances}]}


@pytest.mark.parametrize("remote", [False, True])
def test_objects_tracked_by_state_are_not_leftovers(harness: Harness, remote: bool):
    found = leftovers()
    diag_target = found["diag"].split("/providers/Microsoft.Insights/")[0]
    rg = f"/subscriptions/{SUB}/resourceGroups/rg-synth"
    # azurerm records diagnostic settings as "<target>|<name>" and Entra applications as "/applications/<object id>".
    tracked = state_of(rg, found["policy"], found["budget"].replace("resourceGroups", "resourcegroups"), f"{diag_target}|diag", "/applications/app-object-id")
    if remote:
        harness.config["env"].update(  # type: ignore[union-attr]
            {"TFSTATE_STORAGE_ACCOUNT": "stsynthetic", "TFSTATE_CONTAINER": "tfstate", "TFSTATE_KEY": "synth.tfstate"}
        )
        harness.config["remote_state"] = tracked
    else:
        state = harness.root / ".azure/synth/infra/terraform.tfstate"
        state.parent.mkdir(parents=True)
        state.write_text(json.dumps(tracked, indent=2))
    harness.config["group_exists"] = True
    harness.config["objects"] = [found["policy"], found["budget"], found["diag"], found["kv"]]
    harness.config["apps"] = ["app-object-id"]
    result = harness.run("check")
    assert result.returncode == 1
    listed = result.stdout.split("does not track:")[1]
    assert found["kv"] in listed
    for path in (found["policy"], found["budget"], found["diag"], rg + "\n", "app-object-id"):
        assert path not in listed
    downloads = [c for c in harness.calls if c[:4] == ["az", "storage", "blob", "download"]]
    assert bool(downloads) is remote
    if remote:
        assert downloads[0][downloads[0].index("--name") :][:2] == ["--name", "synth.tfstate"]


def test_remote_environment_without_state_blob_treats_everything_as_left_over(harness: Harness):
    harness.config["env"]["TFSTATE_STORAGE_ACCOUNT"] = "stsynthetic"  # type: ignore[index]
    harness.config["objects"] = [leftovers()["policy"]]
    result = harness.run("check")
    assert result.returncode == 1
    assert leftovers()["policy"] in result.stdout
    assert not any(c[:4] == ["az", "storage", "blob", "download"] for c in harness.calls)


AI_TARGET = f"/subscriptions/{SUB}/resourceGroups/rg-synth/providers/Microsoft.CognitiveServices/accounts/ais-synth-{token('synth')}"
AI_DIAG = f"{AI_TARGET}/providers/Microsoft.Insights/diagnosticSettings/diag"


@pytest.mark.parametrize("resource_id", [f"{AI_TARGET}|diag", AI_DIAG])
def test_delete_untracked_diagnostic_accepts_terraform_and_arm_ids(harness: Harness, resource_id: str):
    state = harness.root / ".azure/synth/infra/terraform.tfstate"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps(state_of(AI_TARGET), indent=2))
    harness.config["objects"] = [AI_TARGET, AI_DIAG]
    result = harness.run("delete-untracked", resource_id)
    assert result.returncode == 0, result.stderr
    assert harness.config["objects"] == [AI_TARGET]
    deletes = [c for c in harness.calls if c[:4] == ["az", "rest", "--method", "delete"]]
    assert len(deletes) == 1
    assert deletes[0][deletes[0].index("--url") + 1] == f"https://management.azure.com{AI_DIAG}?api-version=2021-05-01-preview"
    assert not any(c[:2] == ["az", "resource"] for c in harness.calls)


@pytest.mark.parametrize("remote", [False, True])
@pytest.mark.parametrize("resource_id", [f"{AI_TARGET}|diag", AI_DIAG.lower()])
def test_delete_untracked_diagnostic_refuses_settings_in_state(harness: Harness, remote: bool, resource_id: str):
    tracked = state_of(f"{AI_TARGET.lower()}|diag")
    if remote:
        harness.config["env"]["TFSTATE_STORAGE_ACCOUNT"] = "stsynthetic"  # type: ignore[index]
        harness.config["remote_state"] = tracked
    else:
        state = harness.root / ".azure/synth/infra/terraform.tfstate"
        state.parent.mkdir(parents=True)
        state.write_text(json.dumps(tracked, indent=2))
    harness.config["objects"] = [AI_TARGET, AI_DIAG]
    result = harness.run("delete-untracked", resource_id)
    assert result.returncode == 1
    assert "is tracked by the Terraform state" in result.stderr
    assert harness.config["objects"] == [AI_TARGET, AI_DIAG]
    assert not any(c[:2] == ["az", "rest"] for c in harness.calls)


@pytest.mark.parametrize("suffix", ["|", "|diag/other", "|diag|other", "/providers/Microsoft.Insights/diagnosticSettings/"])
def test_delete_untracked_rejects_invalid_diagnostic_names(harness: Harness, suffix: str):
    result = harness.run("delete-untracked", f"{AI_TARGET}{suffix}")
    assert result.returncode == 1
    assert "invalid diagnostic setting name" in result.stderr
    assert not any(c[0] == "az" for c in harness.calls)


@pytest.mark.parametrize("resource_id", [f"{AI_TARGET}|diag", AI_DIAG])
def test_delete_untracked_diagnostic_stops_on_read_error(harness: Harness, resource_id: str):
    harness.config["objects"] = [AI_TARGET, AI_DIAG]
    harness.config["error"] = True
    result = harness.run("delete-untracked", resource_id)
    assert result.returncode == 1
    assert "AuthorizationFailed" in result.stderr
    assert "cannot read" in result.stderr
    assert harness.config["objects"] == [AI_TARGET, AI_DIAG]
    assert not any(c[:4] == ["az", "rest", "--method", "delete"] for c in harness.calls)
