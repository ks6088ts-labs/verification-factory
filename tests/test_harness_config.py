from __future__ import annotations

import asyncio
import json
import shutil

import pytest

from factory.agents.a1_understanding import AssetIndex, run_a1
from factory.canonical import digest
from factory.config import get_settings, reset_settings_cache
from factory.governance import CharterViolation
from factory.harness.config import HarnessConfigError, load_bundle, restore_bundle
from factory.harness.models import ScriptedModel
from factory.harness.runtime import Budget, Trace


class RecordingModel(ScriptedModel):
    def __init__(self):
        super().__init__(lambda messages: "{}")
        self.requests = []

    async def complete(self, request, definition):
        self.requests.append(request)
        return await super().complete(request, definition)


def test_company_configuration_changes_the_real_sdk_prompt_model_tools_and_limits(env, harness_root):
    original = harness_root / "agents/a1-understanding.agent.md"
    alternate = harness_root / "agents/company-understanding.agent.md"
    alternate.write_text(original.read_text() + "\nSYNTHETIC_COMPANY_PROMPT\n")
    skill = harness_root / "skills/company-tone"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: company-tone\ndescription: Synthetic company-specific narrative style.\n---\nSYNTHETIC_COMPANY_SKILL\n")
    (harness_root / "harness/profiles/bank-b.json").write_text(
        json.dumps(
            {
                "profile_id": "company-b",
                "model": "gpt-4o",
                "agents": {
                    "a1-understanding": {
                        "definition": "agents/company-understanding.agent.md",
                        "skills": ["factory-gateway-understanding", "company-tone"],
                        "tools": ["get_static_graph", "submit_catalog"],
                        "limits": {"max_llm_calls": 1},
                    }
                },
            }
        )
    )
    observed = {}
    for bank in ("bank-a", "bank-b"):
        bundle = load_bundle(bank)
        model = RecordingModel()
        budget = Budget.default(bundle)
        trace = Trace("a1", f"config-{bank}", None, bundle=bundle)
        asyncio.run(run_a1(AssetIndex.load(get_settings().synthetic_dir / "legacy-gateway"), model, budget, trace))
        observed[bank] = (model.requests[0], budget, bundle)
    a, b = observed["bank-a"], observed["bank-b"]
    assert (a[0]["model"], b[0]["model"]) == ("gpt-6.3-astra", "gpt-4o")
    assert {t["function"]["name"] for t in b[0]["tools"]} == {"get_static_graph", "submit_catalog"}
    assert len(a[0]["tools"]) == 5
    assert "SYNTHETIC_COMPANY_PROMPT" in json.dumps(b[0]["messages"])
    assert "SYNTHETIC_COMPANY_SKILL" in json.dumps(b[0]["messages"])
    assert "SYNTHETIC_COMPANY" not in json.dumps(a[0]["messages"])
    assert b[1].max_llm_calls == 1 and a[1].max_llm_calls == 30
    assert a[2].sha256 != b[2].sha256


@pytest.mark.parametrize(
    "changes",
    [
        {"unknown_setting": True},
        {"limits": {"max_llm_calls": True}},
        {"agents": {"a6-other": {}}},
        {"agents": {"a1-understanding": {"tools": ["send_payment"]}}},
        {"agents": {"a1-understanding": {"skills": ["missing-skill"]}}},
        {"agents": {"a1-understanding": {"definition": "../outside.agent.md"}}},
        {"agents": {"a1-understanding": {"tools": None}}},
    ],
)
def test_invalid_configuration_is_not_replaced_by_defaults(harness_root, changes):
    (harness_root / "harness/profiles/bank-a.json").write_text(json.dumps({"profile_id": "bad", **changes}))
    with pytest.raises((HarnessConfigError, CharterViolation)):
        load_bundle("bank-a")


def test_in_country_deployment_replaces_the_profile_model_for_every_agent(env, monkeypatch):
    monkeypatch.setenv("FACTORY_DEFAULT_MODEL", "gpt-4o")
    reset_settings_cache()
    try:
        assert {a.model for a in load_bundle("bank-a").agents} == {"gpt-4o"}
        assert {a.model for a in load_bundle("bank-a", model="chosen").agents} == {"chosen"}
    finally:
        monkeypatch.undo()
        reset_settings_cache()


def test_missing_bundle_duplicate_keys_and_unknown_scope_fail_closed(harness_root, tmp_path):
    with pytest.raises(HarnessConfigError, match="missing"):
        load_bundle("bank-a", root=tmp_path / "missing")
    with pytest.raises(HarnessConfigError, match="scope"):
        load_bundle("bank-c")
    (harness_root / "harness/profiles/bank-a.json").write_text('{"profile_id":"a","profile_id":"b"}')
    with pytest.raises(HarnessConfigError, match="duplicate"):
        load_bundle("bank-a")


def test_legacy_environment_tuning_is_not_silently_ignored(harness_root, monkeypatch):
    monkeypatch.setenv("BUDGET_MAX_LLM_CALLS", "99")
    with pytest.raises(HarnessConfigError, match="move legacy agent settings"):
        load_bundle()


def test_scope_paths_and_executable_yaml_tags_are_rejected(harness_root):
    manifest_path = harness_root / "harness/harness.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["scopes"]["../outside"] = "harness/profiles/bank-a.json"
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(HarnessConfigError):
        load_bundle()
    del manifest["scopes"]["../outside"]
    manifest_path.write_text(json.dumps(manifest))
    definition = harness_root / "agents/a1-understanding.agent.md"
    definition.write_text("---\nname: a1-understanding\ndescription: !!python/object:builtins.object {}\n---\nNever execute this configuration.\n")
    with pytest.raises(HarnessConfigError):
        load_bundle()


def test_skill_resources_cannot_escape_the_bundle_or_execute_scripts(harness_root, tmp_path):
    root = harness_root / "skills/factory-gateway-understanding"
    references = root / "references"
    references.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside synthetic fixture")
    link = references / "outside.txt"
    link.symlink_to(outside)
    with pytest.raises(HarnessConfigError, match="escapes root"):
        load_bundle()
    link.unlink()
    scripts = root / "scripts"
    scripts.mkdir()
    (scripts / "unsafe.py").write_text("raise AssertionError('never execute')\n")
    with pytest.raises(HarnessConfigError, match="read-only"):
        load_bundle()


def test_snapshot_is_location_independent_and_detects_modified_content(harness_root, tmp_path, monkeypatch):
    original = load_bundle()
    relocated = tmp_path / "relocated"
    shutil.copytree(harness_root, relocated)
    monkeypatch.chdir(tmp_path)
    assert load_bundle(root=relocated).sha256 == original.sha256
    restored = restore_bundle(original.model_dump(mode="json"), original.sha256, "bank-a")
    assert restored == original
    corrupted = original.model_dump(mode="json")
    corrupted["agents"][0]["prompt"] += " altered"
    with pytest.raises(HarnessConfigError, match="mismatch"):
        restore_bundle(corrupted, original.sha256, "bank-a")
    with pytest.raises(HarnessConfigError, match="scope"):
        restore_bundle(original.model_dump(mode="json"), original.sha256, "bank-b")


@pytest.mark.parametrize(("field", "old_version"), [("sdk_version", "1.0.35"), ("runtime_version", "1.0.112")])
def test_incompatible_version_snapshot_is_rejected_even_with_matching_digest(harness_root, field, old_version):
    snapshot = load_bundle().model_dump(mode="json")
    snapshot[field] = old_version
    with pytest.raises(HarnessConfigError, match="invalid run harness snapshot"):
        restore_bundle(snapshot, digest(snapshot), "bank-a")
