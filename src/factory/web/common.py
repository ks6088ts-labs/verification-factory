"""Shared web helpers: templates, static files, health endpoints, error pages."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from html import escape
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from factory.auth import DEV_USERS, Principal, principal_from_request
from factory.config import get_settings
from factory.web import guidance

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
STATIC_DIR = Path(__file__).parent / "static"
STATIC_VERSION = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(STATIC_DIR.iterdir()))).hexdigest()[:12]

NAV = {
    "bank": [("/", "Workspace"), ("/drills", "Drills"), ("/evidence", "Evidence"), ("/wave", "Mock wave"), ("/audit", "Audit")],
    "fed": [("/", "Wave readiness"), ("/monitor", "Monitoring"), ("/audit", "Audit")],
}
# Mount points of `factory dev`; in Azure every portal has its own host name.
LOCAL_PORTALS = [("/bank-a", "Bank-A"), ("/bank-b", "Bank-B"), ("/fed", "Federation")]

STATUS_ICON = {
    "Passed": "✔",
    "Ready": "✔",
    "Accepted": "✔",
    "Completed": "■",
    "Sealed": "■",
    "Delivered": "✔",
    "Approved": "✔",
    "Verified": "✔",
    "Available": "✔",
    "Failed": "✖",
    "NotReady": "✖",
    "Rejected": "✖",
    "Contradicted": "✖",
    "Hold": "⏸",
    "Held": "⏸",
    "OnHold": "⏸",
    "Suspended": "⏸",
    "Unknown": "?",
    "Unverified": "?",
    "Unresolved": "?",
    "Incomplete": "◐",
    "Running": "▶",
    "InCutover": "▶",
    "Cutover": "▶",
    "Fresh": "▶",
    "Queued": "…",
    "WaitingForHuman": "✋",
    "Pending": "…",
    "Invalidated": "⊘",
    "Unavailable": "⊘",
    "Expired": "⊘",
    "Cancelled": "⊘",
}


STATUS_LABEL = {
    "WaitingForHuman": "Waiting for human",
    "NotReady": "Not ready",
    "OnHold": "On hold",
    "InCutover": "In cutover",
    "AwaitingDecision": "Awaiting decision",
    "RevokePending": "Withdrawal pending",
}


def tone(value: Any) -> str:
    """The color class of a status. The badge and everything else that is colored by a status use this one mapping."""
    return {"✔": "ok", "✖": "bad", "⏸": "warn", "?": "unk", "◐": "unk", "⊘": "off", "✋": "warn", "▶": "live"}.get(STATUS_ICON.get(str(value), ""), "neutral")


def badge(value: Any) -> str:
    v = str(value)
    return f'<span class="badge {tone(v)}"><span aria-hidden="true">{STATUS_ICON.get(v, "•")}</span> {escape(STATUS_LABEL.get(v, v))}</span>'


TEMPLATES.env.globals.update(
    badge=badge,
    tone=tone,
    chart_segments=guidance.chart_segments,
    shared_counts=guidance.shared_counts,
    step_icons=guidance.STEP_ICONS,
    explain=guidance.explain,
    explained_codes=guidance.explained_codes,
    role_label=guidance.role_label,
    required_role=guidance.required_role,
    step_labels=guidance.STEP_LABELS,
    run_type_labels=guidance.RUN_TYPE_LABELS,
    fault_labels=guidance.FAULT_LABELS,
    monitor_rules=guidance.MONITOR_RULES,
    static_version=STATIC_VERSION,
)


def safe_return_path(value: str) -> str | None:
    """A path on this host made of plain segments, or None. Anything else could leave the site."""
    if not value.startswith("/"):
        return None
    segments = value[1:].removesuffix("/").split("/")
    return value if value == "/" or all(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", s) for s in segments) else None


def _local_stand_in(step: guidance.NextStep) -> tuple[str, dict[str, Any]] | None:
    """The local sign-in user who can take this step."""
    return next(((key, u) for key, u in DEV_USERS.items() if step.role in u["roles"] and not u.get("app") and u["oid"] not in step.not_by), None)


def _shell(request: Request, title: str, principal: Principal) -> dict[str, Any]:
    s = get_settings()
    prefix = request.scope.get("root_path", "")
    kind = getattr(request.app.state, "nav", "")
    bank = getattr(request.app.state, "bank_id", "")
    scope = f"Bank.{bank}." if bank else "Federation."
    nav = NAV.get(kind, [])
    here = request.url.path.removeprefix(prefix) or "/"
    is_local = not s.is_azure
    # `factory dev` mounts the portals side by side; a portal served alone has no siblings to link to.
    mounted = is_local and prefix in dict(LOCAL_PORTALS)
    return {
        "title": title,
        "principal": principal,
        "prefix": prefix,
        "settings": s,
        "is_local": is_local,
        "portal_name": getattr(request.app.state, "portal_name", bank) if bank else "Federation" if kind else "Local",
        "nav": nav,
        "nav_current": next((path for path, _ in nav[1:] if here == path or here.startswith(f"{path}/")), "/"),
        "roles_here": [guidance.role_label(r) for r in sorted(principal.roles) if r.startswith(scope)] if kind else [],
        "portals": LOCAL_PORTALS if mounted or (is_local and not kind) else [],
        "dev_users": DEV_USERS if is_local and kind else {},
        "login_path": "/bank-a/dev/login" if kind == "fed" else f"{prefix}/dev/login",
        "return_to": request.url.path if request.method == "GET" else f"{prefix}/",
        "local_stand_in": _local_stand_in if is_local else lambda step: None,
    }


def render(request: Request, template: str, title: str, *, status_code: int = 200, **ctx: Any) -> HTMLResponse:
    shell = _shell(request, title, principal_from_request(request))
    return TEMPLATES.TemplateResponse(request, template, {**shell, **ctx}, status_code=status_code)


class _Static(StaticFiles):
    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "private, max-age=86400"  # the URL carries a content hash
        return response


def add_static(app: FastAPI) -> None:
    app.mount("/static", _Static(directory=STATIC_DIR), name="static")


def add_local_index(app: FastAPI) -> None:
    """Start page of `factory dev`, which mounts every portal in one process."""
    add_static(app)

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        return render(request, "local_index.html", "Local demo", users=DEV_USERS, login_path="/bank-a/dev/login")


def add_common(app: FastAPI, role: str, ready: Callable[[], tuple[bool, str]] | None = None) -> None:
    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok", "role": role}

    @app.get("/readyz", include_in_schema=False)
    def readyz() -> Any:
        if ready is not None:
            ok, detail = ready()
            if not ok:
                return JSONResponse({"status": "not-ready", "role": role, "detail": detail}, status_code=503)
        return {"status": "ready", "role": role}

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> Any:
        if request.url.path.startswith(f"{request.scope.get('root_path', '')}/api") or "application/json" in request.headers.get("accept", ""):
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
        return render(request, "error.html", f"Error {exc.status_code}", status_code=exc.status_code, detail=exc.detail, status=exc.status_code)
