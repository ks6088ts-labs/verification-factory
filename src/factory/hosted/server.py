"""Hosted-agent container entry point (``factory hosted serve``): the Foundry runtime contract.

Port 8088 (or ``PORT``), ``GET /readiness`` and ``POST /invocations``. The default image serves the contract with the
minimal FastAPI app below (uvicorn handles SIGTERM gracefully), which is also what the offline tests exercise. If the
official ``azure-ai-agentserver-invocations`` adapter is present it is used instead; it is not locked here because it
would downgrade a shared dependency (wrapt) of the default environment.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from factory.hosted.handlers import handle

MAX_BODY_BYTES = 4 * 1024 * 1024


def create_app(client_factory: Callable[[str | None], Any] | None = None) -> FastAPI:
    app = FastAPI(title="factory hosted agent", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/readiness")
    def readiness() -> dict[str, str]:
        return {"status": "ready"}

    @app.post("/invocations")
    async def invocations(request: Request) -> JSONResponse:
        body = await request.body()
        if len(body) > MAX_BODY_BYTES:
            return JSONResponse({"status": "refused", "reason": "PayloadTooLarge"}, status_code=413)
        try:
            payload = await request.json()
        except ValueError:
            return JSONResponse({"status": "refused", "reason": "InvalidJson"}, status_code=400)
        if not isinstance(payload, dict):
            return JSONResponse({"status": "refused", "reason": "InvalidInvocation"}, status_code=400)
        return JSONResponse(await handle(payload, client_factory))

    return app


def serve() -> None:  # pragma: no cover - process entry point
    port = int(os.environ.get("PORT", "8088"))
    try:
        from azure.ai.agentserver.invocations import InvocationAgentServerHost  # type: ignore[import-not-found]
    except ImportError:
        import uvicorn

        uvicorn.run(create_app(), host="0.0.0.0", port=port, log_level="warning")
        return
    host = InvocationAgentServerHost()

    @host.invoke_handler
    async def handle_invoke(request: Request) -> JSONResponse:
        payload = await request.json()
        if not isinstance(payload, dict):
            return JSONResponse({"status": "refused", "reason": "InvalidInvocation"}, status_code=400)
        return JSONResponse(await handle(payload))

    host.run()
