from __future__ import annotations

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

if tool == "azd":
    if args[:2] == ["env", "get-value"]:
        if args[2] not in config["env"] or not config["env"][args[2]]:
            print("key not found")
            sys.exit(1)
        print(config["env"][args[2]])
    elif args[:2] == ["env", "set"]:
        config["env"][args[2]] = args[3]
        save()
    else:
        sys.exit("unexpected azd command")
elif tool == "az":
    if args[:2] == ["account", "show"]:
        print("user" if option("--query") == "user.type" else "{}")
    elif args[:2] == ["group", "exists"]:
        print("true" if config["group_exists"] else "false")
    elif args[:2] == ["group", "create"]:
        config["group_exists"] = True
        save()
    elif args[:2] == ["tag", "update"]:
        pass
    elif args[:3] == ["storage", "account", "show"]:
        if not config["exists"]:
            sys.exit(1)
        if option("--query") == "id":
            print("/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-synthetic/providers/Microsoft.Storage/storageAccounts/stsynthetic")
        else:
            print(config["public_access"] + ":" + config["default_action"])
    elif args[:3] == ["storage", "account", "create"]:
        config["exists"] = True
        save()
    elif args[:3] == ["storage", "account", "update"]:
        pass
    elif args[:3] == ["storage", "container-rm", "exists"]:
        print("true")
    elif args[:4] == ["storage", "account", "blob-service-properties", "update"]:
        pass
    elif args[:4] == ["storage", "account", "network-rule", "list"]:
        print("")
    elif args[:4] == ["storage", "account", "network-rule", "add"]:
        pass
    elif args[:3] == ["ad", "signed-in-user", "show"]:
        print("00000000-0000-0000-0000-000000000002")
    elif args[:3] == ["role", "assignment", "list"]:
        print("synthetic-role" if config["role_assigned"] else "")
    elif args[:3] == ["role", "assignment", "create"]:
        config["role_assigned"] = True
        save()
    elif args[:2] == ["lock", "create"]:
        pass
    elif args[:3] == ["storage", "blob", "list"]:
        remaining = config["blob_failures"]
        if remaining:
            if remaining > 0:
                config["blob_failures"] -= 1
                save()
            print("ERROR: " + config["blob_error"], file=sys.stderr)
            sys.exit(1)
        print("0")
    else:
        sys.exit("unexpected az command: " + " ".join(args))
elif tool == "terraform":
    args = args[1:]
    if args[0] == "init":
        pass
    elif args[:2] == ["state", "pull"]:
        print(json.dumps(config["state"], indent=2))
    elif args[:2] == ["state", "push"]:
        config["state"] = json.loads(Path(args[2]).read_text())
        save()
    else:
        sys.exit("unexpected terraform command")
elif tool != "sleep":
    sys.exit("unexpected tool")
"""

REPO = Path(__file__).resolve().parents[1]
DEFAULT_TAGS = json.loads((REPO / "infra/default_tags.json").read_text())

STATE = {
    "version": 4,
    "serial": 1,
    "lineage": "synthetic-lineage",
    "resources": [{"mode": "managed", "type": "synthetic", "name": "fixture", "instances": []}],
}


@dataclass
class Harness:
    root: Path
    config: dict[str, object]

    @property
    def local_state(self) -> Path:
        return self.root / ".azure/synthetic/infra/terraform.tfstate"

    @property
    def calls(self) -> list[list[str]]:
        log = self.root / "calls.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def run(self, command: str) -> subprocess.CompletedProcess[str]:
        (self.root / "stub.json").write_text(json.dumps(self.config))
        result = subprocess.run(
            ["/bin/sh", str(self.root / "scripts/azd/tfstate.sh"), command],
            cwd=self.root,
            env={"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "HOME": str(self.root), "STUB_ROOT": str(self.root)},
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.config = json.loads((self.root / "stub.json").read_text())
        return result


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    scripts = tmp_path / "scripts/azd"
    scripts.mkdir(parents=True)
    shutil.copyfile(REPO / "scripts/azd/tfstate.sh", scripts / "tfstate.sh")
    (tmp_path / "infra").mkdir()
    shutil.copyfile(REPO / "infra/default_tags.json", tmp_path / "infra/default_tags.json")
    (tmp_path / ".azure/synthetic/infra").mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("az", "azd", "terraform", "sleep"):
        executable = bin_dir / tool
        executable.write_text(f"#!{sys.executable}\n{STUB}")
        executable.chmod(0o700)
    return Harness(
        tmp_path,
        {
            "env": {
                "AZURE_ENV_NAME": "synthetic",
                "AZURE_SUBSCRIPTION_ID": "00000000-0000-0000-0000-000000000001",
                "TFSTATE_SUBSCRIPTION_ID": "00000000-0000-0000-0000-000000000001",
                "TFSTATE_RESOURCE_GROUP": "rg-synthetic",
                "TFSTATE_STORAGE_ACCOUNT": "stsynthetic",
                "TFSTATE_CONTAINER": "tfstate",
                "TFSTATE_KEY": "synthetic.tfstate",
                "OPERATOR_IP": "192.0.2.1",
            },
            "group_exists": True,
            "exists": False,
            "public_access": "Enabled",
            "default_action": "Allow",
            "role_assigned": True,
            "blob_failures": 0,
            "blob_error": "AuthorizationFailure",
            "state": {"version": 4, "resources": []},
        },
    )


@pytest.mark.parametrize("operator_ip", ["", "192.0.2.1"])
def test_new_account_allows_public_network_with_entra_only(harness: Harness, operator_ip: str):
    env = harness.config["env"]
    assert isinstance(env, dict)
    env["OPERATOR_IP"] = operator_ip
    result = harness.run("bootstrap")
    assert result.returncode == 0, result.stderr
    create = next(call for call in harness.calls if call[:4] == ["az", "storage", "account", "create"])
    for flag, value in [
        ("--public-network-access", "Enabled"),
        ("--default-action", "Allow"),
        ("--allow-shared-key-access", "false"),
        ("--allow-blob-public-access", "false"),
        ("--min-tls-version", "TLS1_2"),
        ("--https-only", "true"),
    ]:
        assert create[create.index(flag) + 1] == value
    assert not any("network-rule" in call for call in harness.calls)
    blob = next(call for call in harness.calls if call[:4] == ["az", "storage", "blob", "list"])
    for flag, value in [("--auth-mode", "login"), ("--num-results", "1"), ("--query", "length(@)")]:
        assert blob[blob.index(flag) + 1] == value
    assert "opted in" in result.stdout


def test_existing_private_account_network_is_unchanged(harness: Harness):
    harness.config.update(exists=True, public_access="Disabled", default_action="Deny")
    result = harness.run("bootstrap")
    assert result.returncode == 0, result.stderr
    update = next(call for call in harness.calls if call[:4] == ["az", "storage", "account", "update"])
    assert "--allow-shared-key-access" in update
    assert not {"--public-network-access", "--default-action", "--bypass"}.intersection(update)
    assert not any("network-rule" in call for call in harness.calls)
    assert any(call[:4] == ["az", "storage", "blob", "list"] for call in harness.calls)


def tag_values(call: list[str]) -> set[str]:
    return set(call[call.index("--tags") + 1 :])


def test_default_tags_file_is_a_flat_string_map():
    assert DEFAULT_TAGS and all(isinstance(k, str) and isinstance(v, str) for k, v in DEFAULT_TAGS.items())
    # tfstate.sh parses one "key": "value" pair per line.
    lines = (REPO / "infra/default_tags.json").read_text().splitlines()
    assert len(lines) == len(DEFAULT_TAGS) + 2


def test_new_state_resources_get_default_tags(harness: Harness):
    harness.config["group_exists"] = False
    result = harness.run("bootstrap")
    assert result.returncode == 0, result.stderr
    expected = {f"{k}={v}" for k, v in DEFAULT_TAGS.items()}
    for prefix in (["az", "group", "create"], ["az", "storage", "account", "create"]):
        call = next(call for call in harness.calls if call[: len(prefix)] == prefix)
        assert tag_values(call) == expected | {"purpose=terraform-state", "project=migration-resilience-factory"}
    assert not any(call[:3] == ["az", "tag", "update"] for call in harness.calls)


def test_existing_state_resources_merge_default_tags(harness: Harness):
    harness.config["exists"] = True
    result = harness.run("bootstrap")
    assert result.returncode == 0, result.stderr
    updates = [call for call in harness.calls if call[:3] == ["az", "tag", "update"]]
    assert [call[call.index("--resource-id") + 1] for call in updates] == [
        "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-synthetic",
        "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-synthetic/providers/Microsoft.Storage/storageAccounts/stsynthetic",
    ]
    for call in updates:
        assert call[call.index("--operation") + 1] == "Merge"
        assert tag_values(call) == {f"{k}={v}" for k, v in DEFAULT_TAGS.items()}


def test_missing_default_tags_file_stops_bootstrap(harness: Harness):
    (harness.root / "infra/default_tags.json").unlink()
    result = harness.run("bootstrap")
    assert result.returncode != 0
    assert "default_tags.json" in result.stderr
    assert not any(call[:2] == ["az", "tag"] or "create" in call for call in harness.calls)


@pytest.mark.parametrize("setting,value", [("public_access", "Disabled"), ("default_action", "Deny")])
def test_new_account_policy_override_fails_before_success(harness: Harness, setting: str, value: str):
    harness.config[setting] = value
    result = harness.run("bootstrap")
    assert result.returncode != 0
    assert "administrator" in result.stderr
    assert "resources" in result.stderr
    assert "opted in" not in result.stdout
    assert not any(call[0] == "terraform" for call in harness.calls)
    assert not any(call[:3] == ["azd", "env", "set"] for call in harness.calls)


@pytest.mark.parametrize("command", ["bootstrap", "sync", "migrate", "pull-local"])
@pytest.mark.parametrize("error", ["AuthorizationFailure", "InvalidAuthenticationInfo"])
def test_blob_failure_stops_without_state_changes(harness: Harness, command: str, error: str):
    harness.config.update(exists=True, public_access="Disabled", default_action="Deny", blob_failures=-1, blob_error=error)
    if command == "migrate":
        harness.local_state.write_text(json.dumps(STATE, indent=2))
    result = harness.run(command)
    assert result.returncode != 0
    assert error in result.stderr
    assert "Entra" in result.stderr
    assert "opted in" not in result.stdout
    assert not any(call[0] in ("terraform", "sleep") for call in harness.calls)
    if command == "migrate":
        assert json.loads(harness.local_state.read_text()) == STATE


@pytest.mark.parametrize("failures,success", [(2, True), (-1, False)])
def test_new_role_permission_propagation_wait_is_bounded(harness: Harness, failures: int, success: bool):
    harness.config.update(role_assigned=False, blob_failures=failures, blob_error="AuthorizationPermissionMismatch")
    result = harness.run("bootstrap")
    assert (result.returncode == 0) is success
    attempts = [call for call in harness.calls if call[:4] == ["az", "storage", "blob", "list"]]
    assert len(attempts) == (4 if success else 6)
    assert len([call for call in harness.calls if call[0] == "sleep"]) == (2 if success else 5)
    if not success:
        assert "opted in" not in result.stdout
        assert "AuthorizationPermissionMismatch" in result.stderr


def test_existing_role_permission_failure_does_not_retry(harness: Harness):
    harness.config.update(blob_failures=-1, blob_error="AuthorizationPermissionMismatch")
    result = harness.run("bootstrap")
    assert result.returncode != 0
    assert "AuthorizationPermissionMismatch" in result.stderr
    assert not any(call[0] == "sleep" for call in harness.calls)


def test_new_role_network_denial_does_not_retry(harness: Harness):
    harness.config.update(role_assigned=False, blob_failures=-1, blob_error="AuthorizationFailure")
    result = harness.run("bootstrap")
    assert result.returncode != 0
    assert "AuthorizationFailure" in result.stderr
    assert not any(call[0] == "sleep" for call in harness.calls)


def test_local_sync_does_not_call_azure(harness: Harness):
    env = harness.config["env"]
    assert isinstance(env, dict)
    env["TFSTATE_STORAGE_ACCOUNT"] = ""
    backend = harness.root / "infra/backend.tf"
    backend.write_text('terraform { backend "azurerm" {} }\n')
    result = harness.run("sync")
    assert result.returncode == 0, result.stderr
    assert not backend.exists()
    assert not any(call[0] in ("az", "terraform") for call in harness.calls)


def test_remote_sync_requires_migration_before_probing(harness: Harness):
    harness.local_state.write_text(json.dumps(STATE, indent=2))
    result = harness.run("sync")
    assert result.returncode != 0
    assert "migrate" in result.stderr
    assert not any(call[0] in ("az", "terraform") for call in harness.calls)


def test_migrate_preserves_state_and_backup(harness: Harness):
    harness.local_state.write_text(json.dumps(STATE, indent=2))
    result = harness.run("migrate")
    assert result.returncode == 0, result.stderr
    assert harness.config["state"] == STATE
    assert not harness.local_state.exists()
    assert json.loads(harness.local_state.with_suffix(".tfstate.migrated").read_text()) == STATE
    backend = json.loads((harness.local_state.parent / "synthetic.conf.json").read_text())
    assert backend["use_azuread_auth"] is True
    assert any(call[:4] == ["az", "storage", "blob", "list"] for call in harness.calls)


def test_migrate_refuses_existing_remote_resources(harness: Harness):
    harness.config["state"] = STATE
    harness.local_state.write_text(json.dumps(STATE, indent=2))
    result = harness.run("migrate")
    assert result.returncode != 0
    assert "refusing to overwrite" in result.stderr
    assert json.loads(harness.local_state.read_text()) == STATE
    assert not any(call[0] == "terraform" and "push" in call for call in harness.calls)


def test_pull_local_preserves_remote_state(harness: Harness):
    harness.config["state"] = STATE
    result = harness.run("pull-local")
    assert result.returncode == 0, result.stderr
    assert json.loads(harness.local_state.read_text()) == STATE
    assert harness.config["state"] == STATE
    env = harness.config["env"]
    assert isinstance(env, dict)
    assert env["TFSTATE_STORAGE_ACCOUNT"] == ""
    assert any(call[:4] == ["az", "storage", "blob", "list"] for call in harness.calls)
