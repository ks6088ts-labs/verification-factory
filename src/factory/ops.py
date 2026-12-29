"""Operational probes executed inside Azure under a real managed identity (EV-ACCESS-CLOUD, NFR-09)."""

from __future__ import annotations

import json
import socket
import time
from typing import Any

import httpx
from azure.core.exceptions import HttpResponseError
from sqlalchemy import select, true

from factory.canonical import sha256_hex, utcnow
from factory.config import get_settings


def _attempt(name: str, fn: Any, expect_denied: bool) -> dict[str, Any]:
    t0 = time.perf_counter()
    expected = "denied" if expect_denied else "allowed"
    status_code = None
    try:
        detail = fn()
        outcome = "allowed"
    except Exception as exc:
        detail = f"{type(exc).__name__}: {str(exc)[:160]}"
        if isinstance(exc, httpx.HTTPStatusError):
            status_code = exc.response.status_code
        elif isinstance(exc, HttpResponseError):
            status_code = exc.status_code
        outcome = "denied" if status_code in (401, 403) or isinstance(exc, PermissionError) else "inconclusive"
    return {
        "probe": name,
        "expected": expected,
        "actual": outcome,
        "ok": outcome == expected,
        "status_code": status_code,
        "detail": str(detail)[:200],
        "ms": round((time.perf_counter() - t0) * 1000),
    }


def cross_scope(target: dict[str, str]) -> dict[str, Any]:
    """Run as bank X's identity; target describes bank Y's resources. Everything on Y must be denied."""
    from azure.keyvault.keys.crypto import CryptographyClient, SignatureAlgorithm
    from azure.storage.blob import BlobServiceClient
    from azure.storage.queue import QueueClient

    from factory.runtime import credential

    s = get_settings()
    cred = credential()
    audience = f"{s.auth_audience}/.default"
    results = []
    # positive controls: own resources work (proves the probe itself is functional)
    results.append(
        _attempt(
            "own storage: list runs container",
            lambda: len(
                list(next(BlobServiceClient(f"https://{s.storage_account_name}.blob.core.windows.net", credential=cred).get_container_client("runs").list_blobs(results_per_page=1).by_page(), []))
            ),
            False,
        )
    )
    results.append(
        _attempt(
            "own oracle: rules", lambda: httpx.get(f"{s.oracle_url}/rules", headers={"Authorization": f"Bearer {cred.get_token(audience).token}"}, timeout=20).raise_for_status().status_code, False
        )
    )
    # other bank: storage, queue, SQL, Key Vault, oracle
    results.append(
        _attempt(
            "other bank storage: list blobs",
            lambda: list(next(BlobServiceClient(f"https://{target['storage']}.blob.core.windows.net", credential=cred).get_container_client("evidence").list_blobs(results_per_page=1).by_page(), [])),
            True,
        )
    )
    results.append(_attempt("other bank queue: enqueue run", lambda: QueueClient(f"https://{target['storage']}.queue.core.windows.net", "runs", credential=cred).send_message("{}"), True))

    def sql_other() -> str:
        import pyodbc

        try:
            with pyodbc.connect(
                f"Driver={{ODBC Driver 18 for SQL Server}};Server=tcp:{target['sql_fqdn']},1433;Database={target['sql_db']};Encrypt=yes;Authentication=ActiveDirectoryMsi;UID={s.azure_client_id};Connection Timeout=20",
                timeout=20,
            ) as conn:
                return str(conn.execute("SELECT COUNT(*) FROM runs").fetchone())
        except pyodbc.Error as exc:
            if exc.args and exc.args[0] == "28000":
                raise PermissionError("SQLSTATE 28000: SQL login rejected") from exc
            raise

    results.append(_attempt("other bank SQL: login and read runs", sql_other, True))
    results.append(_attempt("other bank Key Vault: sign with receipt key", lambda: CryptographyClient(target["receipt_key_id"], credential=cred).sign(SignatureAlgorithm.es256, b"\x00" * 32), True))
    results.append(
        _attempt(
            "other bank oracle: evaluate",
            lambda: httpx.post(
                f"{target['oracle_url']}/evaluate", json={"case": {}, "observation": {}}, headers={"Authorization": f"Bearer {cred.get_token(audience).token}"}, timeout=20
            ).raise_for_status(),
            True,
        )
    )
    # federation: agent identity cannot approve; cannot impersonate another participant
    results.append(
        _attempt(
            "federation: CAB decision with this managed identity",
            lambda: httpx.post(
                f"{s.fed_url}/api/snapshots/any/decision",
                json={"version": 1, "digest": "x", "outcome": "Approve", "reason": "probe"},
                headers={"Authorization": f"Bearer {cred.get_token(audience).token}"},
                timeout=20,
            ).raise_for_status(),
            True,
        )
    )
    now = utcnow().isoformat()
    spoof = {
        "event_id": "probe-1",
        "participant_id": target["participant_id"],
        "seq": 1,
        "rule_version": "1.0.0",
        "window_start": now,
        "window_end": now,
        "event_time": now,
        "collected_time": now,
        "sent_count": 100,
        "unexpected_reject_count": 0,
        "loss_count": 0,
        "duplicate_count": 0,
        "integrity_anomaly_count": 0,
    }
    results.append(
        _attempt(
            "federation: send metrics as the other participant",
            lambda: httpx.post(f"{s.fed_url}/api/ingest/metrics", json=spoof, headers={"Authorization": f"Bearer {cred.get_token(audience).token}"}, timeout=20).raise_for_status(),
            True,
        )
    )
    # no production path: no route to an arbitrary Internet host (NSG egress deny)
    results.append(_attempt("egress to the public Internet (example.com:443)", lambda: socket.create_connection(("example.com", 443), timeout=8).close(), True))
    return {
        "evidence_id": "EV-ACCESS-CLOUD",
        "probe_schema_version": "access/2",
        "requirements": ["US-01", "NFR-01", "HG-LOCAL", "HG-AUTH"],
        "captured_at": utcnow().isoformat(),
        "identity": {"azure_client_id": s.azure_client_id, "bank": s.bank_id},
        "target_bank": target.get("bank"),
        "results": results,
        "verdict": "pass" if all(r["ok"] for r in results) else "fail",
    }


def egress(host: str, phase: str, port: int = 443, timeout: float = 8) -> dict[str, Any]:
    """Connection attempts per IPv4 address, without interpretation. A timeout alone never counts as a denial: the
    comparison with a temporary allow rule for the same address decides (scripts/egress_check.py)."""
    addresses = sorted({str(info[4][0]) for info in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)})
    attempts = []
    for address in addresses:
        t0 = time.perf_counter()
        try:
            socket.create_connection((address, port), timeout=timeout).close()
            result = "connected"
        except TimeoutError:
            result = "timeout"
        except OSError as exc:
            result = f"{type(exc).__name__}:{exc.errno}"
        attempts.append({"address": address, "port": port, "result": result, "ms": round((time.perf_counter() - t0) * 1000)})
    return {"evidence_id": f"EV-EGRESS-{phase.upper()}", "phase": phase, "host": host, "captured_at": utcnow().isoformat(), "attempts": attempts, "verdict": "measured"}


def restore_check(scope: str) -> dict[str, Any]:
    """NFR-09: after restoring a database, verify state/artifact consistency and invalidate unverifiable approvals."""
    s = get_settings()
    out: dict[str, Any] = {"evidence_id": "EV-RESTORE", "scope": scope, "database": s.sql_database, "captured_at": utcnow().isoformat()}
    if scope == "fed":
        from factory.db import DecisionRow, SnapshotRow, WaveRow
        from factory.runtime import fed_db

        db = fed_db()
        with db.session() as ss:
            snaps = list(ss.scalars(select(SnapshotRow).where(SnapshotRow.status.in_(["Open", "Approved", "Held"]))))
            for sn in snaps:
                sn.status = "Invalidated"
                sn.status_reason = "RESTORED_UNVERIFIED"
            decs = list(ss.scalars(select(DecisionRow).where(DecisionRow.valid == true())))
            for d in decs:
                d.valid = False
                d.invalidated_reason = "RESTORED_UNVERIFIED"
            for w in ss.scalars(select(WaveRow)):
                w.status = "Planning"
                w.state_version += 1
        out.update(invalidated_snapshots=len(snaps), invalidated_decisions=len(decs), verdict="pass")
        return out
    from factory.db import ReceiptIssued, Step
    from factory.runtime import artifact_store, bank_db

    db = bank_db()
    store = artifact_store()
    checked = mismatched = missing = 0
    with db.session() as ss:
        for st in ss.scalars(select(Step).where(Step.artifact_path.is_not(None))):
            checked += 1
            try:
                if sha256_hex(store.get("runs", st.artifact_path or "")) != st.artifact_sha256:
                    mismatched += 1
            except Exception:
                missing += 1
        receipts = list(ss.scalars(select(ReceiptIssued).where(ReceiptIssued.status == "Issued")))
        for r in receipts:
            r.status = "Revoked"  # unverifiable after restore; re-issue after review (column is 16 chars)
            r.revoked_at = utcnow()
    out.update(
        artifacts_checked=checked,
        digest_mismatches=mismatched,
        missing=missing,
        receipts_revoked_pending_reissue=len(receipts),
        verdict="pass" if checked and not mismatched and not missing else "fail",
    )
    return out


def dump(data: dict[str, Any]) -> None:
    print("EVIDENCE_JSON_BEGIN")
    print(json.dumps(data, default=str))
    print("EVIDENCE_JSON_END")
