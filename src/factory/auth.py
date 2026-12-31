"""Caller identity. In Azure, Container Apps Easy Auth validates Entra tokens and forwards X-MS-CLIENT-PRINCIPAL;
the app decides scope and roles server-side (never from request bodies). Locally a dev header/cookie is used."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field

from fastapi import HTTPException, Request

from factory import obs
from factory.config import get_settings

OID_CLAIMS = ("http://schemas.microsoft.com/identity/claims/objectidentifier", "oid")
NAME_CLAIMS = ("name", "preferred_username", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name")
ROLE_CLAIMS = ("roles", "http://schemas.microsoft.com/ws/2008/06/identity/claims/role")

DEV_USERS = {
    "alice": {"oid": "dev-alice", "name": "Alice (Bank-A/B operator, PMO)", "roles": ["Bank.bank-a.Operator", "Bank.bank-b.Operator", "Federation.PMO", "Platform.Operator"]},
    "bob": {
        "oid": "dev-bob",
        "name": "Bob (CAB, bank auditors, resilience lead)",
        "roles": ["Federation.CAB", "Bank.bank-a.Auditor", "Bank.bank-b.Auditor", "Bank.bank-a.ResilienceLead", "Bank.bank-b.ResilienceLead"],
    },
    "dave": {"oid": "dev-dave", "name": "Dave (second CAB member)", "roles": ["Federation.CAB", "Federation.Reader"]},
    "carol": {"oid": "dev-carol", "name": "Carol (Bank-A operator only)", "roles": ["Bank.bank-a.Operator"]},
    "expert": {"oid": "dev-expert", "name": "Expert (synthetic legacy reviewer)", "roles": ["Bank.bank-a.LegacyExpert", "Bank.bank-b.LegacyExpert"]},
    "agent": {"oid": "dev-agent-mi", "name": "worker managed identity", "roles": ["Bank.bank-a.Reader", "Federation.CAB"], "app": True},
}


@dataclass
class Principal:
    oid: str
    name: str
    roles: set[str] = field(default_factory=set)
    kind: str = "user"  # user | agent | app | anonymous

    @property
    def is_agent(self) -> bool:
        return self.kind in ("agent", "app")

    def has_role(self, role: str) -> bool:
        return role in self.roles

    def bank_roles(self, bank_id: str) -> set[str]:
        prefix = f"Bank.{bank_id}."
        return {r[len(prefix) :] for r in self.roles if r.startswith(prefix)}


def principal_from_request(request: Request) -> Principal:
    s = get_settings()
    header = request.headers.get("x-ms-client-principal")
    if header:
        data = json.loads(base64.b64decode(header))
        claims: dict[str, list[str]] = {}
        for c in data.get("claims", []):
            claims.setdefault(c["typ"], []).append(c["val"])
        oid = next((claims[k][0] for k in OID_CLAIMS if k in claims), "unknown")
        name = next((claims[k][0] for k in NAME_CLAIMS if k in claims), oid)
        roles = {r for k in ROLE_CLAIMS for r in claims.get(k, [])}
        idtyp = (claims.get("idtyp") or [""])[0]
        kind = "user"
        if idtyp == "app" or ("scp" not in claims and "http://schemas.microsoft.com/identity/claims/scope" not in claims and not any(k in claims for k in ("name", "preferred_username"))):
            kind = "app"
        if oid.lower() in s.agent_principals:
            kind = "agent"
        return Principal(oid=oid, name=name, roles=roles, kind=kind)
    if s.factory_dev_auth or not s.is_azure:
        key = request.headers.get("x-dev-user") or request.cookies.get("dev_user") or ""
        u = DEV_USERS.get(key)
        if u:
            return Principal(oid=u["oid"], name=u["name"], roles=set(u["roles"]), kind="agent" if u.get("app") else "user")
    return Principal(oid="anonymous", name="anonymous", kind="anonymous")


def require(request: Request, *, role: str | None = None, any_roles: set[str] | None = None) -> Principal:
    p = principal_from_request(request)
    if p.kind == "anonymous":
        raise HTTPException(401, "authentication required")
    if role and not p.has_role(role):
        obs.event("security.denied", action="authorize", role=role, path=request.url.path, actor_type=p.kind)
        obs.denials.add(1, {"action": "authorize"})
        raise HTTPException(403, f"role {role} required")
    if any_roles and not (p.roles & any_roles):
        obs.event("security.denied", action="authorize", path=request.url.path, actor_type=p.kind)
        obs.denials.add(1, {"action": "authorize"})
        raise HTTPException(403, "insufficient role")
    return p


def require_human(request: Request, *, role: str | None = None, any_roles: set[str] | None = None) -> Principal:
    """Human-only actions (approvals, permits, sharing, cleanup sign-off): agent and app identities are refused even
    if a role was assigned to them by mistake."""
    p = require(request, role=role, any_roles=any_roles)
    if p.is_agent:
        obs.event("security.denied", action="human_only", path=request.url.path, actor_type=p.kind, reason="HumanRequired")
        obs.denials.add(1, {"action": "human_only"})
        raise HTTPException(403, "HumanRequired")
    return p
