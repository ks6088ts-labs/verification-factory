from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

DATE = "261108"
ENV = "cap6-261108"
SUB = "00000000-0000-0000-0000-000000000001"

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
    # Atomic replace: stubs in one shell pipeline run concurrently and must never read a half-written file.
    temporary = config_path.with_name(f"stub.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(config))
    os.replace(temporary, config_path)

def option(name):
    return args[args.index(name) + 1] if name in args else ""

def env():
    return config["envs"][config["selected"]]

if tool == "azd":
    if args[:2] == ["env", "new"]:
        name = args[2]
        config["envs"][name] = {"AZURE_ENV_NAME": name, "AZURE_LOCATION": option("--location"), "AZURE_SUBSCRIPTION_ID": option("--subscription")}
        (root / ".azure" / name).mkdir(parents=True, exist_ok=True)
        (root / ".azure" / name / ".env").write_text("")
        config["selected"] = name
    elif args[:2] == ["env", "select"]:
        config["selected"] = args[2]
    elif args[:2] == ["env", "get-value"]:
        value = env().get(args[2], "")
        if not value:
            print("ERROR: key not found")
            sys.exit(1)
        print(value)
    elif args[:2] == ["env", "set"]:
        env()[args[2]] = args[3]
    elif args[:2] == ["env", "get-values"]:
        for key, value in env().items():
            print(f'{key}="{value}"')
    elif args[:2] == ["auth", "login"]:
        sys.exit(0 if config["azd_signed_in"] else 1)
    elif args[0] == "up":
        name = config["selected"]
        for bank in ("BANK_A", "BANK_B", "FED"):
            env()[f"{bank}_PORTAL_URL"] = f"https://{bank.lower()}.example.invalid"
        env()["SERVICE_APP_IMAGE_NAME"] = "acr.example.invalid/app:azd-deploy-1"
        if env().get("TFSTATE_STORAGE_ACCOUNT"):
            config["blob_exists"] = True
        else:
            state = root / ".azure" / name / "infra" / "terraform.tfstate"
            state.parent.mkdir(parents=True, exist_ok=True)
            state.write_text('{"resources": [{"mode": "managed"}]}')
    elif args[0] in ("provision", "down"):
        pass
    else:
        sys.exit("unexpected azd command: " + " ".join(args))
    save()
elif tool == "az":
    if args[:2] == ["account", "show"]:
        if not config["az_signed_in"]:
            sys.exit(1)
        query = option("--query")
        print(config["subscription"] if query == "id" else config["user_type"] if query == "user.type" else "{}")
    elif args[:2] == ["account", "get-access-token"]:
        print("synthetic-graph-token")
    elif args[:3] == ["ad", "signed-in-user", "show"]:
        print("alice@example.invalid")
    elif args[:3] == ["storage", "blob", "exists"]:
        print("true" if config["blob_exists"] else "false")
    elif args[:3] == ["storage", "blob", "delete"] or args[:2] in (["lock", "delete"], ["group", "delete"]):
        pass
    else:
        sys.exit("unexpected az command: " + " ".join(args))
elif tool == "curl":
    if "https://graph.microsoft.com/v1.0/me" in args:
        assert "synthetic-graph-token" not in " ".join(args), "token must not be a command-line argument"
        print(config["graph_code"], end="")
    else:
        print(config["http_code"], end="")
elif tool == "base64":
    print("eA==", end="")
elif tool == "sha256sum":
    import hashlib
    print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest() + "  -")
elif tool not in ("terraform", "uv", "openssl", "sleep"):
    sys.exit("unexpected tool")
"""

# Hook and helper stand-ins: they record their call; bootstrap opts the environment in like tfstate.sh does.
HELPER = """#!/bin/sh
set -eu
printf '["%s", "%s"]\\n' "$(basename "$0")" "${1:-}" >>"$STUB_ROOT/calls.jsonl"
case "$(basename "$0") ${1:-}" in
  "tfstate.sh bootstrap")
    get() { _v=$(azd env get-value "$1" 2>/dev/null) || _v=; printf '%s' "$_v"; }
    [ -n "$(get TFSTATE_STORAGE_ACCOUNT)" ] || azd env set TFSTATE_STORAGE_ACCOUNT sttfstateshared
    [ -n "$(get TFSTATE_RESOURCE_GROUP)" ] || azd env set TFSTATE_RESOURCE_GROUP rg-tfstate-migration-resilience-factory
    azd env set TFSTATE_CONTAINER tfstate
    azd env set TFSTATE_SUBSCRIPTION_ID "$(azd env get-value AZURE_SUBSCRIPTION_ID)"
    : >infra/backend.tf ;;
  "leftovers.sh check") exit "${LEFTOVERS_RC:-0}" ;;
esac
"""

REPO = Path(__file__).resolve().parents[1]


@dataclass
class Harness:
    root: Path
    config: dict[str, object] = field(default_factory=dict)

    @property
    def calls(self) -> list[list[str]]:
        log = self.root / "calls.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def env(self, name: str = ENV) -> dict[str, str]:
        envs = self.config["envs"]
        assert isinstance(envs, dict)
        return envs[name]

    def run(self, *args: str, **variables: str) -> subprocess.CompletedProcess[str]:
        return self._run("scripts/azd/deploy.sh", *args, **{"DEPLOY_DATE": DATE, **variables})

    def hook(self, name: str) -> subprocess.CompletedProcess[str]:
        return self._run(f"scripts/azd/{name}")

    def _run(self, script: str, *args: str, **variables: str) -> subprocess.CompletedProcess[str]:
        (self.root / "stub.json").write_text(json.dumps(self.config))
        base = {"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "HOME": str(self.root), "STUB_ROOT": str(self.root)}
        result = subprocess.run(
            ["/bin/sh", str(self.root / script), *args],
            cwd=self.root,
            env={**base, **variables},
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.config = json.loads((self.root / "stub.json").read_text())
        return result

    def index(self, call: list[str]) -> int:
        return next(i for i, c in enumerate(self.calls) if c[: len(call)] == call)


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    scripts = tmp_path / "scripts/azd"
    scripts.mkdir(parents=True)
    shutil.copyfile(REPO / "scripts/azd/deploy.sh", scripts / "deploy.sh")
    for helper in ("tfstate.sh", "preprovision.sh", "leftovers.sh"):
        (scripts / helper).write_text(HELPER)
        (scripts / helper).chmod(0o700)
    (tmp_path / "infra").mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("az", "azd", "terraform", "uv", "openssl", "curl", "sha256sum", "base64", "sleep"):
        executable = bin_dir / tool
        executable.write_text(f"#!{sys.executable}\n{STUB}")
        executable.chmod(0o700)
    return Harness(
        tmp_path,
        {
            "envs": {},
            "selected": "",
            "subscription": SUB,
            "az_signed_in": True,
            "azd_signed_in": True,
            "blob_exists": False,
            "http_code": "200",
            "graph_code": "200",
            "user_type": "user",
        },
    )


def test_local_derives_every_name_from_one_date_and_deploys_demo_defaults(harness: Harness):
    result = harness.run("local")
    assert result.returncode == 0, result.stderr
    env = harness.env()
    assert env["AZURE_ENV_NAME"] == ENV
    assert (env["AZURE_LOCATION"], env["AZURE_SUBSCRIPTION_ID"]) == ("japaneast", SUB)
    assert env["DEMO_SINGLE_USER"] == "on"
    for key in ("REQUESTER_UPN", "APPROVER_UPN", "CAB_MEMBER_UPN", "LEGACY_EXPERT_UPN", "OPERATOR_IP", "AI_GATEWAY", "DEFENDER_FOR_AI", "AGENT_HOST"):
        assert env[key] == ""
    assert "TFSTATE_STORAGE_ACCOUNT" not in env
    assert ["azd", "up", "--no-prompt"] in harness.calls
    assert not any(call[0] == "tfstate.sh" for call in harness.calls)
    assert f"azd env select {ENV}" in result.stdout


def test_given_settings_and_settings_file_override_defaults(harness: Harness):
    settings = harness.root / "governed.env"
    settings.write_text('DEMO_SINGLE_USER=""\nAPPROVER_UPN=bob@example.invalid\n')
    result = harness.run("local", "--settings", str(settings), CAB_MEMBER_UPN="dave@example.invalid", AI_GATEWAY="apim")
    assert result.returncode == 0, result.stderr
    env = harness.env()
    assert (env["DEMO_SINGLE_USER"], env["APPROVER_UPN"]) == ("", "bob@example.invalid")
    assert (env["CAB_MEMBER_UPN"], env["AI_GATEWAY"]) == ("dave@example.invalid", "apim")


@pytest.mark.parametrize("doc", ["infra/DEPLOY.md", "infra/DEPLOY.ja.md"])
def test_documented_settings_file_matches_script_defaults_and_takes_precedence(harness: Harness, doc: str):
    template = re.search(r"cat > \.azure/deploy\.env <<'EOF'\n(.*?)\nEOF\n", (REPO / doc).read_text(), re.S)
    assert template, "settings file template missing"
    settings = harness.root / "deploy.env"
    settings.write_text(template[1] + "\n")
    result = harness.run("remote", "--settings", str(settings), AI_GATEWAY="apim")
    assert result.returncode == 0, result.stderr
    reference = Harness(harness.root, {**harness.config, "envs": {}})
    assert reference.run("local", DEPLOY_DATE="261110").returncode == 0
    keys = [line.split("=", 1)[0] for line in template[1].splitlines() if re.match(r"^[A-Z_]+=", line)]
    assert "TFSTATE_DEDICATED" in keys
    for key in keys:
        if key != "TFSTATE_DEDICATED":
            assert harness.env().get(key) == reference.env("cap6-261110").get(key), key
    assert harness.env()["AI_GATEWAY"] == ""
    assert harness.env()["TFSTATE_STORAGE_ACCOUNT"] == "sttfstateshared"


def test_rerun_of_existing_environment_changes_only_given_settings(harness: Harness):
    assert harness.run("local", APPROVER_UPN="bob@example.invalid").returncode == 0
    result = harness.run("local", ENV_NAME=ENV, DEPLOY_DATE="261201", AI_GATEWAY="apim-private")
    assert result.returncode == 0, result.stderr
    env = harness.env()
    assert (env["APPROVER_UPN"], env["DEMO_SINGLE_USER"], env["AI_GATEWAY"]) == ("bob@example.invalid", "on", "apim-private")
    assert sum(call[:2] == ["azd", "env"] and call[2] == "new" for call in harness.calls) == 1
    assert list(harness.config["envs"]) == [ENV]  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("settings", "returncode", "expert"),
    [
        ({"DEMO_SINGLE_USER": "on"}, 0, "alice@example.invalid"),
        ({"APPROVER_UPN": "bob@example.invalid"}, 0, ""),
        ({"APPROVER_UPN": "bob@example.invalid", "LEGACY_EXPERT_UPN": "erin@example.invalid"}, 0, "erin@example.invalid"),
        ({"APPROVER_UPN": "bob@example.invalid", "LEGACY_EXPERT_UPN": "Alice@Example.invalid"}, 1, "Alice@Example.invalid"),
    ],
    ids=["demo-defaults-to-requester", "governed-empty-warns", "governed-distinct", "governed-self-review-refused"],
)
def test_preprovision_resolves_the_legacy_expert(harness: Harness, settings: dict[str, str], returncode: int, expert: str):
    shutil.copyfile(REPO / "scripts/azd/preprovision.sh", harness.root / "scripts/azd/preprovision.sh")
    harness.config["envs"] = {ENV: {"AZURE_ENV_NAME": ENV, "GITHUB_REPO": "owner/repo", **settings}}
    harness.config["selected"] = ENV
    (harness.root / ".azure" / ENV).mkdir(parents=True)
    (harness.root / ".azure" / ENV / "kit-publisher.pem").write_text("synthetic\n")
    result = harness.hook("preprovision.sh")
    assert result.returncode == returncode, result.stdout + result.stderr
    env = harness.env()
    assert env["REQUESTER_UPN"] == "alice@example.invalid"
    assert env.get("LEGACY_EXPERT_UPN", "") == expert
    if not settings.get("LEGACY_EXPERT_UPN") and settings.get("DEMO_SINGLE_USER") != "on":
        assert "LEGACY_EXPERT_UPN is not set" in result.stdout
    if returncode:
        assert "LEGACY_EXPERT_UPN must differ from REQUESTER_UPN" in result.stderr


def test_remote_dedicated_account_is_named_from_the_same_date(harness: Harness):
    result = harness.run("remote", TFSTATE_DEDICATED="on")
    assert result.returncode == 0, result.stderr
    env = harness.env()
    digest = hashlib.sha256(f"{SUB}/{ENV}".encode()).hexdigest()[:8]
    assert env["TFSTATE_STORAGE_ACCOUNT"] == f"sttfstate{DATE}{digest}"
    assert len(env["TFSTATE_STORAGE_ACCOUNT"]) <= 24
    assert env["TFSTATE_RESOURCE_GROUP"] == f"rg-tfstate-{ENV}"
    assert env["TFSTATE_KEY"] == f"ama-capstone.{ENV}.tfstate"
    assert harness.index(["tfstate.sh", "bootstrap"]) < harness.index(["azd", "up"])
    assert any(call[:3] == ["az", "storage", "blob"] and call[3] == "exists" for call in harness.calls)


def test_remote_shared_account_is_left_to_bootstrap(harness: Harness):
    result = harness.run("remote")
    assert result.returncode == 0, result.stderr
    sets = [call[3] for call in harness.calls if call[:3] == ["azd", "env", "set"]]
    assert sets.index("TFSTATE_KEY") < sets.index("TFSTATE_STORAGE_ACCOUNT")
    assert harness.env()["TFSTATE_STORAGE_ACCOUNT"] == "sttfstateshared"


def test_first_deployment_provisions_again_for_image_dependent_settings(harness: Harness):
    assert harness.run("remote").returncode == 0
    assert harness.index(["azd", "up"]) < harness.index(["azd", "provision", "--no-prompt"])
    assert harness.index(["azd", "provision", "--no-prompt"]) < harness.index(["az", "storage", "blob", "exists"])
    first = len(harness.calls)
    result = harness.run("remote")
    assert result.returncode == 0, result.stderr
    assert not any(call[:2] == ["azd", "provision"] for call in harness.calls[first:])


def test_preview_plans_with_hook_inputs_and_does_not_deploy(harness: Harness):
    result = harness.run("local", "--preview")
    assert result.returncode == 0, result.stderr
    assert harness.index(["preprovision.sh"]) < harness.index(["azd", "provision", "--preview"])
    assert not any(call[:2] == ["azd", "up"] for call in harness.calls)
    assert f"ENV_NAME={ENV}" in result.stdout


@pytest.mark.parametrize("name", ["cap6-1234567890x", "Cap6", "cap6--1", "cap6-", "6cap"])
def test_invalid_environment_names_stop_before_azure(harness: Harness, name: str):
    result = harness.run("local", ENV_NAME=name)
    assert result.returncode != 0
    assert "ENV_NAME must be" in result.stderr
    assert not harness.calls


@pytest.mark.parametrize("variables", [{"DEPLOY_DATE": "2611"}, {"DEPLOY_DATE": "261332"}, {"DEPLOY_DATE": "1794117233"}, {"TFSTATE_DEDICATED": "yes"}])
def test_invalid_inputs_are_rejected(harness: Harness, variables: dict[str, str]):
    result = harness.run("remote", **variables)
    assert result.returncode != 0
    assert not any(call[:2] == ["azd", "up"] for call in harness.calls)


@pytest.mark.parametrize(("key", "message"), [("az_signed_in", "az login"), ("azd_signed_in", "azd is not signed in")])
def test_sign_in_is_required(harness: Harness, key: str, message: str):
    harness.config[key] = False
    result = harness.run("local")
    assert result.returncode != 0
    assert message in result.stderr


def test_graph_token_rejected_by_continuous_access_evaluation_stops_before_azure_changes(harness: Harness):
    harness.config["graph_code"] = "401"
    result = harness.run("remote")
    assert result.returncode != 0
    assert "az logout && az login" in result.stderr
    assert not any(call[0] in ("azd", "tfstate.sh") and call[1:2] != ["auth"] for call in harness.calls)


def test_graph_check_is_skipped_for_non_user_principals(harness: Harness):
    harness.config["user_type"] = "servicePrincipal"
    harness.config["graph_code"] = "401"
    result = harness.run("local")
    assert result.returncode == 0, result.stderr
    assert not any(call[:3] == ["az", "account", "get-access-token"] for call in harness.calls)


def test_state_mode_of_an_existing_environment_is_kept(harness: Harness):
    assert harness.run("remote").returncode == 0
    result = harness.run("local", ENV_NAME=ENV)
    assert result.returncode != 0
    assert "uses remote state" in result.stderr

    assert harness.run("local", DEPLOY_DATE="261109").returncode == 0
    result = harness.run("remote", ENV_NAME="cap6-261109")
    assert result.returncode != 0
    assert "migrate" in result.stderr


def test_existing_environment_in_another_subscription_is_refused(harness: Harness):
    assert harness.run("local").returncode == 0
    harness.config["subscription"] = "00000000-0000-0000-0000-000000000002"
    result = harness.run("local", ENV_NAME=ENV)
    assert result.returncode != 0
    assert "az account set" in result.stderr


def test_unhealthy_portal_fails_after_deploy(harness: Harness):
    harness.config["http_code"] = "503"
    result = harness.run("local")
    assert result.returncode != 0
    assert "not healthy" in result.stderr


def test_down_requires_an_existing_environment_name(harness: Harness):
    result = harness.run("down", DEPLOY_DATE="")
    assert result.returncode != 0
    assert "set DEPLOY_DATE or ENV_NAME" in result.stderr
    result = harness.run("down")
    assert result.returncode != 0
    assert not any(call[:2] == ["azd", "down"] for call in harness.calls)


@pytest.mark.parametrize("dedicated", ["", "on"])
def test_down_removes_environment_state_blob_and_only_a_dedicated_account(harness: Harness, dedicated: str):
    assert harness.run("remote", TFSTATE_DEDICATED=dedicated).returncode == 0
    result = harness.run("down", ENV_NAME=ENV)
    assert result.returncode == 0, result.stderr
    assert ["azd", "down", "--force", "--purge", "--no-prompt"] in harness.calls
    assert harness.index(["leftovers.sh", "check"]) < harness.index(["az", "storage", "blob", "delete"])
    group_deletes = [call for call in harness.calls if call[:2] == ["az", "group"] and call[2] == "delete"]
    assert bool(group_deletes) == (dedicated == "on")
    if dedicated:
        assert f"rg-tfstate-{ENV}" in group_deletes[0]


def test_one_exported_date_addresses_the_same_environment_for_preview_deploy_and_down(harness: Harness):
    for args in (["local", "--preview"], ["local"], ["down"]):
        result = harness.run(*args)
        assert result.returncode == 0, result.stderr
    assert list(harness.config["envs"]) == [ENV]  # type: ignore[arg-type]
    assert ["azd", "env", "select", ENV] in harness.calls
    assert ["azd", "down", "--force", "--purge", "--no-prompt"] in harness.calls


def test_down_reports_leftovers(harness: Harness):
    assert harness.run("local").returncode == 0
    result = harness.run("down", ENV_NAME=ENV, LEFTOVERS_RC="1")
    assert result.returncode != 0
    assert "leftovers.sh purge" in result.stderr
