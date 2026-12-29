"""Bank-side output gate (US-12, NFR-11): only allow-listed, aggregated, non-identifying fields leave the bank.

Checks: exact field allow-list, forbidden patterns (account numbers, transaction-derived hashes, raw XML, kana
text from customer names), bank-specific sensitive dictionary, minimum bucket size (suppression, never zero-fill)
and a differencing-query limit per population. Denials are logged in the bank; nothing is sent.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from factory import obs
from factory.canonical import utcnow
from factory.contracts import Reason
from factory.db import Database, ExportLog


@dataclass
class GateResult:
    allowed: bool
    payload: dict[str, Any]
    reasons: list[str] = field(default_factory=list)
    suppressed_fields: list[str] = field(default_factory=list)


class ExportGate:
    def __init__(self, kit_dir: Path, sensitive_terms: list[str]) -> None:
        self.policy = json.loads((kit_dir / "rules" / "export-policy.json").read_text())
        self.patterns = [re.compile(p, re.I) for p in self.policy["forbidden_patterns"]]
        self.sensitive = [t.lower() for t in sensitive_terms if t]

    def check(self, kind: str, payload: dict[str, Any], db: Database | None = None, population_key: str | None = None) -> GateResult:
        allowed_fields = set(self.policy["receipt_fields" if kind == "receipt" else "metric_fields"])
        reasons: list[str] = []
        extra = sorted(set(payload) - allowed_fields)
        if extra:
            reasons.append(f"field_not_allowed:{','.join(extra)}")
        for k, v in payload.items():
            values = v if isinstance(v, list) else [v]
            for item in values:
                if isinstance(item, str):
                    if k not in ("event_id", "receipt_id", "version_token", "issued_at", "expires_at", "window_start", "window_end", "event_time", "collected_time") and any(
                        p.search(item) for p in self.patterns
                    ):
                        reasons.append(f"forbidden_content:{k}")
                    if any(t in item.lower() for t in self.sensitive):
                        reasons.append(f"sensitive_term:{k}")
                    if k in ("event_id", "receipt_id", "version_token") and re.search(r"[0-9a-f]{32,}", item, re.I):
                        reasons.append(f"hash_like_identifier:{k}")
            if k == "reason_codes":
                bad = [c for c in values if c not in self.policy["allowed_reason_codes"]]
                if bad:
                    reasons.append("reason_code_not_allowed")
        out = dict(payload)
        suppressed = []
        min_bucket = self.policy["min_bucket_size"]
        for f in self.policy["count_fields_subject_to_suppression"]:
            if f in out and out[f] is not None and 0 < int(out[f]) < min_bucket:
                suppressed.append(f)
        if suppressed:
            # Small populations: suppress all counts of the window; the federation sees Unknown, never zero.
            for f in ("sent_count", "unexpected_reject_count", "loss_count", "duplicate_count", "integrity_anomaly_count"):
                if f in out:
                    out[f] = None
            out["suppressed"] = True
        if db is not None and population_key:
            with db.session() as s:
                recent = s.scalar(select(func.count()).select_from(ExportLog).where(ExportLog.population_key == population_key, ExportLog.at > utcnow() - timedelta(hours=1)))
            if (recent or 0) >= self.policy["max_queries_per_population_per_hour"]:
                reasons.append("differencing_limit")
        allowed = not reasons
        if db is not None:
            with db.session() as s:
                s.add(ExportLog(kind=kind, outcome="sent" if allowed else "denied", reasons=reasons + ([Reason.SUPPRESSED.value] if suppressed else []), population_key=population_key))
        if not allowed:
            obs.event("security.denied", action="export", kind=kind, reason=Reason.EXPORT_DENIED.value, detail=";".join(r.split(":")[0] for r in reasons))
            obs.denials.add(1, {"action": "export"})
        return GateResult(allowed, out if allowed else {}, reasons, suppressed)
