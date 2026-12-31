from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import func, select
from typer.testing import CliRunner

from factory.auth import Principal
from factory.bank_services import review_catalog
from factory.cli import app
from factory.contracts import CatalogReviewRequest, RunRequest
from factory.db import Run
from factory.eval import harness
from factory.harness.config import load_bundle
from factory.harness.mcp import FactoryBridge, create_server
from factory.harness.models import ScriptedModel
from factory.orchestrator import Orchestrator
from factory.runtime import bank_db
from factory.web import bank_app


def _bridge(bank="bank-a", user="alice"):
    api = bank_app.create_bank_app("bank-a")
    return FactoryBridge(bank, "http://factory.test/", transport=httpx.ASGITransport(app=api), headers={"x-dev-user": user})


@pytest.mark.asyncio
async def test_mcp_formal_run_uses_the_shared_sdk_runner_and_independent_evidence(env, monkeypatch):
    monkeypatch.setattr(bank_app, "dispatch", lambda bank, run_id: "test")
    bridge = _bridge()
    server = create_server(bridge)
    tools = await server.list_tools()
    assert {t.name for t in tools} == {"validate_harness", "start_run", "get_run", "get_evidence"}
    metadata = await server.call_tool("validate_harness", {})
    assert metadata.structured_content["sha256"] == load_bundle().sha256
    request = RunRequest(ai_mode="agent", permit_id=harness._permit("bank-a"), idempotency_key="mcp-run")
    created = await server.call_tool("start_run", {"request": request.model_dump(mode="json")})
    run_id = created.structured_content["run_id"]
    assert created.structured_content["harness_sha256"] == load_bundle().sha256
    runner = Orchestrator("bank-a", client_factory=lambda model: ScriptedModel(lambda messages: "{}"))
    assert (await asyncio.to_thread(runner.process, run_id)).value == "WaitingForHuman"
    waiting = (await server.call_tool("get_run", {"run_id": run_id})).structured_content
    assert waiting["reason"] == "CatalogReviewRequired"
    expert = Principal("dev-expert", "Synthetic expert", {"Bank.bank-a.LegacyExpert"})
    review_catalog(
        "bank-a",
        run_id,
        expert,
        CatalogReviewRequest(
            state_version=waiting["state_version"], catalog_sha256=waiting["steps"]["a1_understanding"]["artifact_sha256"], decision="Approved", reasons="synthetic human review outside MCP"
        ),
    )
    assert (await asyncio.to_thread(runner.process, run_id)).value == "Completed"
    observed = await server.call_tool("get_run", {"run_id": run_id})
    result = observed.structured_content
    assert result["bank_scope"] == "bank-a" and result["status"] == "Completed"
    assert result["steps"]["a1_understanding"]["summary"]["harness"]["sha256"] == result["harness_sha256"]
    package_id = result["steps"]["a5_evidence"]["summary"]["package_id"]
    evidence = await server.call_tool("get_evidence", {"package_id": package_id})
    assert evidence.structured_content["verification"]["ok"]
    assert evidence.structured_content["review_status"] == "Pending"
    assert evidence.structured_content["manifest"]["harness"]["sha256"] == result["harness_sha256"]
    duplicate = await bridge.start_run(request)
    assert duplicate["run_id"] == run_id and duplicate["created"] is False


@pytest.mark.asyncio
async def test_mcp_scope_mismatch_and_permissions_block_before_run_creation(env, monkeypatch):
    monkeypatch.setattr(bank_app, "dispatch", lambda bank, run_id: pytest.fail("must not dispatch"))
    with pytest.raises(ToolError, match="ScopeDenied"):
        await _bridge("bank-b").start_run(RunRequest(ai_mode="baseline", idempotency_key="foreign"))
    with pytest.raises(ToolError, match="HTTP 401"):
        await _bridge(user="unknown").start_run(RunRequest(ai_mode="baseline", idempotency_key="anonymous"))
    with bank_db("bank-a").session() as session:
        assert session.scalar(select(func.count()).select_from(Run)) == 0


@pytest.mark.asyncio
async def test_mcp_and_worker_must_agree_on_the_exact_bundle(env, monkeypatch):
    from factory.harness import mcp

    other = load_bundle().model_copy(update={"profile_id": "different-reviewed-profile"})
    monkeypatch.setattr(mcp, "load_bundle", lambda *args, **kwargs: other)
    monkeypatch.setattr(bank_app, "dispatch", lambda bank, run_id: pytest.fail("must not dispatch"))
    with pytest.raises(ToolError, match="HTTP 400"):
        await _bridge().start_run(RunRequest(ai_mode="baseline", idempotency_key="mismatch"))
    with bank_db("bank-a").session() as session:
        assert session.scalar(select(func.count()).select_from(Run)) == 0


@pytest.mark.asyncio
async def test_mcp_rejects_untyped_scope_paths_and_unexposed_human_actions(env):
    server = create_server(_bridge())
    with pytest.raises(ToolError):
        await server.call_tool("start_run", {"request": {"idempotency_key": "bad", "bank_id": "bank-b", "actor": "auditor"}})
    with pytest.raises(ToolError):
        await server.call_tool("get_run", {"run_id": "../../permits"})
    with pytest.raises(ToolError):
        await server.call_tool("approve_evidence", {"package_id": "pkg-123"})


def test_cli_inspects_configuration_without_starting_a_runtime_and_preserves_registration(env, tmp_path):
    runner = CliRunner()
    result = runner.invoke(app, ["harness", "validate", "--scope", "bank-a"])
    assert result.exit_code == 0 and json.loads(result.stdout)["sha256"] == load_bundle().sha256
    assert runner.invoke(app, ["harness", "inspect", "--scope", "unknown"]).exit_code == 2
    out = tmp_path / ".mcp.json"
    assert runner.invoke(app, ["harness", "export-mcp", "--out", str(out)]).exit_code == 0
    original = out.read_bytes()
    assert set(json.loads(original)["mcpServers"]) == {"factoryHarness"}
    assert runner.invoke(app, ["harness", "export-mcp", "--out", str(out)]).exit_code != 0
    assert out.read_bytes() == original


def test_workspace_mcp_registration_keeps_the_canonical_factory_entry():
    from factory.config import PROJECT_ROOT

    canonical = json.loads((PROJECT_ROOT / ".github/mcp.json").read_text())["mcpServers"]
    workspace = json.loads((PROJECT_ROOT / ".mcp.json").read_text())["mcpServers"]
    assert workspace["factoryHarness"] == canonical["factoryHarness"]


@pytest.mark.asyncio
async def test_canonical_mcp_registration_works_over_real_stdio(tmp_path):
    from mcp.client import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    from factory.config import PROJECT_ROOT

    registration = json.loads((PROJECT_ROOT / ".github/mcp.json").read_text())["mcpServers"]["factoryHarness"]
    parameters = StdioServerParameters(
        command=registration["command"],
        args=registration["args"],
        cwd=PROJECT_ROOT,
        env={"BANK_ID": "bank-a", "FACTORY_ENV": "local", "DATA_DIR": str(tmp_path), "FACTORY_HARNESS_DIR": str(PROJECT_ROOT / ".github")},
    )
    async with stdio_client(parameters) as (read, write), ClientSession(read, write, read_timeout_seconds=20) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert {t.name for t in tools.tools} == set(registration["tools"])
        result = await session.call_tool("validate_harness")
        assert not result.is_error
        assert result.structured_content["sha256"] == load_bundle().sha256
