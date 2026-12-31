"""Oracle access for workers. In Azure the oracle is a separate Container App with its own identity;
Easy Auth admits only this bank's worker identity. Locally it runs in-process with the same code path."""

from __future__ import annotations

from typing import Any, Protocol

import httpx

from factory.config import get_settings


class OracleClient(Protocol):
    def evaluate(self, case: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]: ...

    def rule_ids(self) -> set[str]: ...


class InProcessOracleClient:
    def __init__(self, bank_id: str) -> None:
        from factory.oracle.engine import Oracle

        s = get_settings()
        if s.is_azure and not (s.golden_dir / bank_id / "expectations.json").exists():
            raise RuntimeError("golden catalogue unavailable in this image: use the oracle service (ORACLE_URL)")
        self._oracle = Oracle(s.kit_dir, s.golden_dir, bank_id)

    def evaluate(self, case: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]:
        return self._oracle.evaluate(case, observation)

    def rule_ids(self) -> set[str]:
        return {r["rule_id"] for r in self._oracle.profile["rules"]}


class HttpOracleClient:
    def __init__(self, base_url: str, audience: str) -> None:
        from factory.runtime import credential

        self._base = base_url.rstrip("/")
        self._scope = f"{audience}/.default"
        self._cred = credential()
        self._http = httpx.Client(timeout=30)
        self._rules: set[str] | None = None

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._cred.get_token(self._scope).token}"}

    def evaluate(self, case: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]:
        r = self._http.post(f"{self._base}/evaluate", json={"case": case, "observation": observation}, headers=self._headers())
        r.raise_for_status()
        return dict(r.json())

    def evaluate_batch(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        r = self._http.post(f"{self._base}/evaluate-batch", json={"items": items}, headers=self._headers(), timeout=120)
        r.raise_for_status()
        return list(r.json()["verdicts"])

    def rule_ids(self) -> set[str]:
        if self._rules is None:
            r = self._http.get(f"{self._base}/rules", headers=self._headers())
            r.raise_for_status()
            self._rules = set(r.json()["rule_ids"])
        return self._rules


def oracle_client(bank_id: str) -> OracleClient:
    s = get_settings()
    if s.is_azure and s.oracle_url and s.auth_audience:
        return HttpOracleClient(s.oracle_url, s.auth_audience)
    return InProcessOracleClient(bank_id)


def evaluate_many(client: OracleClient, pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> list[dict[str, Any]]:
    if isinstance(client, HttpOracleClient):
        out: list[dict[str, Any]] = []
        for i in range(0, len(pairs), 50):
            out.extend(client.evaluate_batch([{"case": c, "observation": o} for c, o in pairs[i : i + 50]]))
        return out
    return [client.evaluate(c, o) for c, o in pairs]
