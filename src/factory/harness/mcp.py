"""A scope-bound MCP entry point to the existing, authenticated factory API."""

from __future__ import annotations

import asyncio
import re
from typing import Annotated, Any

import httpx
from azure.core.exceptions import ClientAuthenticationError
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from factory import obs
from factory.config import get_settings
from factory.contracts import RunRequest
from factory.governance import CharterViolation
from factory.harness.config import HarnessConfigError, load_bundle
from factory.policy import PolicyError

RunId = Annotated[str, Field(pattern=r"^run-[a-z0-9-]{1,64}$")]
PackageId = Annotated[str, Field(pattern=r"^pkg-[a-z0-9-]{1,64}$")]


def inspect_harness(scope: str) -> dict[str, Any]:
    bundle = load_bundle(scope)
    return {
        "status": "valid",
        **bundle.ref(),
        "limits": bundle.limits.model_dump(),
        "agents": [{"name": a.name, "model": a.model, "tools": list(a.tools), "skills": list(a.skills), "limits": a.limits.model_dump(), "deadline_s": a.deadline_s} for a in bundle.agents],
    }


class FactoryBridge:
    def __init__(self, bank_id: str, api_url: str, *, transport: httpx.AsyncBaseTransport | None = None, headers: dict[str, str] | None = None) -> None:
        url = httpx.URL(api_url)
        if url.scheme not in ("http", "https") or not url.host or url.userinfo or url.query or url.fragment:
            raise HarnessConfigError("factory API URL must be an HTTP(S) base URL without credentials, query or fragment")
        if transport is None and url.scheme == "http" and url.host not in {"localhost", "127.0.0.1", "::1"}:
            raise HarnessConfigError("unencrypted factory API connections are restricted to loopback")
        self.bank_id, self.api_url, self.transport, self.headers = bank_id, str(url).rstrip("/") + "/", transport, headers

    async def _headers(self) -> dict[str, str]:
        if self.headers is not None:
            return dict(self.headers)
        settings = get_settings()
        if settings.factory_mcp_dev_user:
            if settings.is_azure or httpx.URL(self.api_url).host not in {"localhost", "127.0.0.1", "::1"}:
                raise ToolError("Local dev authentication cannot be used with a remote or Azure API")
            return {"x-dev-user": settings.factory_mcp_dev_user}
        if settings.factory_api_scope:
            from factory.runtime import credential

            try:
                token = await asyncio.to_thread(credential().get_token, settings.factory_api_scope)
            except ClientAuthenticationError as exc:
                obs.event("harness.mcp_auth_failed", scope=self.bank_id, reason=type(exc).__name__)
                raise ToolError("Factory API authentication unavailable") from exc
            return {"Authorization": f"Bearer {token.token}"}
        raise ToolError("Configure FACTORY_API_SCOPE, or explicitly set FACTORY_MCP_DEV_USER for the local synthetic portal")

    async def _call(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(base_url=self.api_url, transport=self.transport, timeout=30, follow_redirects=False) as client:
                response = await client.request(method, path, headers=await self._headers(), json=payload)
        except httpx.HTTPError as exc:
            obs.event("harness.mcp_failed", scope=self.bank_id, operation=path.split("/")[1], reason=type(exc).__name__)
            raise ToolError(f"Factory API unavailable: {type(exc).__name__}") from exc
        if not 200 <= response.status_code < 300:
            obs.event("harness.mcp_failed", scope=self.bank_id, operation=path.split("/")[1], status=response.status_code)
            raise ToolError(f"Factory API refused the request: HTTP {response.status_code}")
        try:
            result = response.json()
        except ValueError as exc:
            raise ToolError("Factory API returned invalid JSON") from exc
        if not isinstance(result, dict):
            raise ToolError("Factory API returned an invalid result shape")
        return result

    async def _check_scope(self) -> None:
        governance = await self._call("GET", "api/governance")
        if governance.get("bank_id") != self.bank_id:
            obs.event("security.denied", action="harness.mcp_scope", scope=self.bank_id)
            raise ToolError("ScopeDenied: the configured API belongs to a different bank")

    def validate(self) -> dict[str, Any]:
        try:
            return inspect_harness(self.bank_id)
        except (HarnessConfigError, PolicyError, CharterViolation) as exc:
            obs.event("harness.configuration_invalid", scope=self.bank_id, reason=type(exc).__name__)
            raise ToolError(f"BlockedConfiguration: {exc}") from exc

    async def start_run(self, request: RunRequest) -> dict[str, Any]:
        await self._check_scope()
        try:
            bundle = load_bundle(self.bank_id, model=request.model if request.ai_mode != "baseline" else None)
        except (HarnessConfigError, PolicyError, CharterViolation) as exc:
            obs.event("harness.configuration_invalid", scope=self.bank_id, reason=type(exc).__name__)
            raise ToolError(f"BlockedConfiguration: {exc}") from exc
        if request.expected_harness_sha256 is not None and request.expected_harness_sha256 != bundle.sha256:
            raise ToolError("HarnessMismatch: the requested configuration is not the local reviewed bundle")
        payload = request.model_copy(update={"expected_harness_sha256": bundle.sha256}).model_dump(mode="json")
        result = await self._call("POST", "api/runs", payload)
        if result.get("bank_scope") != self.bank_id or result.get("harness_sha256") != bundle.sha256 or not isinstance(result.get("run_id"), str):
            obs.event("security.denied", action="harness.mcp_result", scope=self.bank_id)
            raise ToolError("HarnessMismatch: API did not acknowledge the requested scope and bundle")
        return result

    async def get_run(self, run_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"run-[a-z0-9-]{1,64}", run_id):
            raise ToolError("Invalid run identifier")
        await self._check_scope()
        result = await self._call("GET", f"api/runs/{run_id}")
        if result.get("bank_scope") != self.bank_id:
            raise ToolError("ScopeDenied: run belongs to another bank")
        return result

    async def get_evidence(self, package_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"pkg-[a-z0-9-]{1,64}", package_id):
            raise ToolError("Invalid evidence identifier")
        await self._check_scope()
        result = await self._call("GET", f"api/evidence/{package_id}")
        if result.get("bank_id") != self.bank_id:
            raise ToolError("ScopeDenied: evidence belongs to another bank")
        return result


def create_server(bridge: FactoryBridge) -> MCPServer:
    server = MCPServer("factoryHarness", log_level="ERROR")

    @server.tool(description="Validate the local reviewed harness and show its digest, scope, models, skills and limits. Does not run a model.")
    def validate_harness() -> dict[str, Any]:
        return bridge.validate()

    @server.tool(description="Request a formal factory run using an existing human-issued permit and a caller-supplied idempotency key. Does not approve or sign anything.")
    async def start_run(request: RunRequest) -> dict[str, Any]:
        return await bridge.start_run(request)

    @server.tool(description="Read the execution status, independent qualification and step summaries of this bank's run.")
    async def get_run(run_id: RunId) -> dict[str, Any]:
        return await bridge.get_run(run_id)

    @server.tool(description="Read this bank's evidence manifest, independent integrity verification and human review status. Verification is not acceptance.")
    async def get_evidence(package_id: PackageId) -> dict[str, Any]:
        return await bridge.get_evidence(package_id)

    return server
